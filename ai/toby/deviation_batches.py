"""Bounded explanations for large selected incidents; never equate omission with normality.

The original BE metrics remain in incident storage. The normal Toby search runs
once. Supplementary calls explain only their assigned metrics and cannot replace
the incident's investigation roles or manufacture a shared cause for a group.
"""
from __future__ import annotations

from copy import deepcopy
import json
import time

from .failures import TobyFailure, failure_code
from .llm_tools import event_dict
from .selected_observation import build_observation, explanation_issues, PROMPT

SINGLE_PASS_ITEMS = 12
BATCH_ITEMS = 8
MAX_EXTRA_CALLS = 6  # Includes repairs; not six successful batches plus unlimited repairs.
MAX_DISPLAY_ITEMS = 500
FINAL_RESERVE_SECONDS = 60


def prepare(db, incident):
    recorded = incident.get('selected_rule_observation') or {}
    if recorded.get('rule_id') not in ('duration_deviation', 'parameter_out_of_range'):
        return None
    items, seen = [], set()
    for raw in recorded.get('items', []):
        key = json.dumps(raw, sort_keys=True, ensure_ascii=False)
        if key not in seen:
            seen.add(key)
            items.append(dict(raw, _metric_id=f'metric-{len(items)+1}'))
    if len(items) <= SINGLE_PASS_ITEMS:
        return None
    from .parallel_evidence_tools import identifiers, is_recovery
    groups, lookup = [], {}
    # A group is a display/search aid, not a causality or shared-recovery verdict.
    for item in items:
        ids = item.get('evidence_event_ids', [])
        rows = [db.execute('SELECT * FROM events WHERE id=?', (eid,)).fetchone() for eid in ids]
        rows = sorted((row for row in rows if row is not None), key=lambda r: (r['ts'], r['id']))
        identity = {(row['pm'], row['module'], row['process_id'], row['step_id'], row['execution_id'],
                     tuple(sorted(identifiers(row['message'])))) for row in rows}
        certain = (rows and len(rows) == len(ids) and len(identity) == 1
                   and rows[0]['execution_id'] is not None and not item.get('evidence_truncated')
                   and not item.get('unpositioned_evidence_count')
                   and item.get('unit') not in (None, '', 'unknown'))
        direction = ('low' if item.get('lower') is not None and item.get('value', 0) < item['lower'] else
                     'high' if item.get('upper') is not None and item.get('value', 0) > item['upper'] else 'unknown')
        key = (item.get('item_key'), item.get('occurrence'), item.get('unit'),
               item.get('lower'), item.get('upper'), item.get('mean_ms'), direction, tuple(identity)) if certain else (item['_metric_id'],)
        index = lookup.get(key)
        group = groups[index] if index is not None else None
        if group and rows:
            intervening = db.execute('''SELECT message,kind FROM events WHERE execution_id=?
                AND (ts>? OR (ts=? AND id>?)) AND (ts<? OR (ts=? AND id<?)) ORDER BY ts,id''',
                (rows[0]['execution_id'], group['last_ts'], group['last_ts'], group['last_id'],
                 rows[0]['ts'], rows[0]['ts'], rows[0]['id'])).fetchall()
            # A normal numeric return cannot be inferred from a Function-mean
            # baseline. If anything intervenes, keep the episodes separate.
            if (intervening or rows[0]['ts'] <= group['last_ts']
                    or any(is_recovery(row['message']) for row in rows)):
                group = None
        if group is None:
            lookup[key] = len(groups)
            group = dict(group_id=f'group-{len(groups)+1}', target=item.get('item_key'),
                         unit=item.get('unit'), item_ids=[], continuity='same_execution_evidence' if certain else 'unconfirmed')
            groups.append(group)
        group['item_ids'].append(item['_metric_id'])
        group.setdefault('start_ts', rows[0]['ts'] if rows else None)
        group.update(last_ts=rows[-1]['ts'] if rows else None, last_id=rows[-1]['id'] if rows else None)
    # Visit different groups before revisiting repeated instances of one group.
    order = [group['item_ids'][n] for n in range(max(len(g['item_ids']) for g in groups))
             for group in groups if n < len(group['item_ids'])]
    by_id = {item['_metric_id']: item for item in items}
    full_incident = deepcopy(incident)
    full_incident['selected_rule_observation']['items'] = items
    full = build_observation(full_incident)
    chosen = order[:BATCH_ITEMS]
    subset = deepcopy(incident)
    subset['selected_rule_observation']['items'] = [by_id[key] for key in chosen]
    subset['selected_rule_observation']['items_truncated'] = True
    subset['deviation_overview'] = dict(total_items=len(items), total_groups=len(groups),
        groups=[{**{k: v for k, v in group.items() if k not in ('last_ts', 'last_id', 'item_ids')},
                 'count': len(group['item_ids'])} for group in groups[:16]],
        omitted_group_summaries=max(0, len(groups)-16),
        assigned_item_ids=chosen, grouping_is_not_causal_proof=True,
        remaining_metrics_are_not_normal=True)
    return dict(incident=subset, full=full, groups=groups, order=order, primary=chosen)


def _unknown(item_id, review_status, reason):
    return dict(item_id=item_id, status='unknown', deviation_role='undetermined', explanation=reason,
                supporting_event_ids=[], counter_event_ids=[], review_status=review_status)


def fit_primary(db, plan, normal):
    """Move excess protected measurements into later calls, never silently drop them."""
    from .parallel_evidence_tools import InvestigationToolsV3
    from .incident_analyzer import _bounded
    incident = plan['incident']
    while True:
        tools = InvestigationToolsV3(db, incident, normal)
        initial = tools.initial()
        initial['selected_observation'] = build_observation(incident)
        try:
            _bounded(initial, 26000)
            return InvestigationToolsV3(db, incident, normal)
        except TobyFailure as error:
            items = incident['selected_rule_observation']['items']
            if error.code != 'EVIDENCE_BUDGET_EXCEEDED' or not items:
                raise
            count = len(items)//2
            incident['selected_rule_observation']['items'] = items[:count]
            plan['primary'] = [item['_metric_id'] for item in items[:count]]
            incident['deviation_overview']['assigned_item_ids'] = plan['primary']


def complete(tools, result, plan, *, base_url, model):
    """Preserve the primary analysis even when a supplementary request fails."""
    if result.get('status') != 'VALID_CITATIONS' or not result.get('answer'):
        return result
    from .incident_analyzer import (_json_response, _TOKEN_COUNTER, _REQUEST_DEADLINE,
                                    _final_context_text, CALL_USAGE)
    from .token_budget import estimate_tokens
    metrics = {m['item_id']: m for m in plan['full']['metrics']}
    explanations = {item['item_id']: dict(item, review_status='reviewed')
                    for item in result['answer'].get('selected_observation_explanations', [])}
    calls, records, visible_union = 0, [], set(result.get('final_input_raw_event_ids', []))
    source_ids = {row['event_id'] for row in result['sources']}
    common_ids = list(dict.fromkeys([tools.anchor['id'], *sorted(source_ids)]))[:64]
    common_rows = [event_dict(row) for eid in common_ids
                   if (row := tools.db.execute('SELECT * FROM events WHERE id=?', (eid,)).fetchone())]
    system = PROMPT + '\nReturn a valid JSON object only: {"selected_observation_explanations": [...]} for the assigned item_ids. '
    system += ('This is a supplementary explanation batch, not a new incident verdict. Do not copy another '
               'metric\'s cause or recovery. Common raw events provide context, not proof of relevance. '
               'Use unknown when this batch lacks an explanatory link. Do not return findings or roles.')
    pending = [key for key in plan['order'] if key not in explanations]
    offset, stop_reason = 0, 'completed'
    while offset < len(pending):
        deadline = _REQUEST_DEADLINE.get()
        if calls >= MAX_EXTRA_CALLS or (deadline and deadline-time.monotonic() < FINAL_RESERVE_SECONDS + 30):
            stop_reason = 'call_budget' if calls >= MAX_EXTRA_CALLS else 'time_budget'
            break
        if len(source_ids) > 800:
            stop_reason = 'source_budget'
            break
        assigned = pending[offset:offset+BATCH_ITEMS]
        text = None
        while assigned:
            observation = {**plan['full'], 'metrics': [metrics[key] for key in assigned]}
            ids = list(dict.fromkeys(eid for metric in observation['metrics'] for eid in metric['evidence_event_ids']))
            rows = [event_dict(row) for eid in ids
                    if (row := tools.db.execute('SELECT * FROM events WHERE id=?', (eid,)).fetchone())]
            context = dict(incident={k: tools.incident.get(k) for k in ('kind','process_id','execution_id')},
                anchor=event_dict(tools.anchor), selected_observation=observation,
                deviation_overview=plan['incident']['deviation_overview'],
                raw_events=list({row['id']: row for row in [*common_rows, *rows]}.values()))
            try:
                text = _final_context_text(context, {row['id'] for row in context['raw_events']})
                counter = _TOKEN_COUNTER.get() or estimate_tokens
                tokens = counter(model, [{'role':'system','content':system}, {'role':'user','content':text}])
                if tokens + 3000 > 30000:
                    raise TobyFailure('TOKEN_BUDGET_EXCEEDED')
                break
            except TobyFailure as error:
                if error.code not in ('TOKEN_BUDGET_EXCEEDED', 'EVIDENCE_BUDGET_EXCEEDED'):
                    raise
                text = None
                if len(assigned) == 1:
                    break
                assigned = assigned[:max(1, len(assigned)//2)]
        if text is None:
            key = assigned[0]
            explanations[key] = _unknown(key, 'not_reviewed', '필수 원문이 요청 예산을 초과해 AI가 검토하지 못했습니다.')
            records.append(dict(item_ids=[key], status='not_reviewed', reason='evidence_budget'))
            offset += 1
            continue
        visible = {row['id'] for row in context['raw_events']} | {tools.anchor['id']}
        error_code, answer, accepted = None, {}, {}
        for attempt in range(2):
            if calls >= MAX_EXTRA_CALLS:
                error_code = 'call_budget'
                break
            if deadline and deadline-time.monotonic() < FINAL_RESERVE_SECONDS + 30:
                error_code = 'time_budget'
                break
            calls += 1
            try:
                # Bound this subcall separately so the worker can still publish
                # the prior successful batches before the overall deadline.
                limit = min(deadline-FINAL_RESERVE_SECONDS, time.monotonic()+90) if deadline else time.monotonic()+90
                token = _REQUEST_DEADLINE.set(limit)
                try:
                    answer = _json_response(base_url, model, system + ('\nPrevious response invalid; return every assigned item with valid visible raw IDs.' if attempt else ''), text, max_tokens=3000, retry_truncated=False)
                finally:
                    _REQUEST_DEADLINE.reset(token)
                visible_union.update(visible)
                candidates = answer.get('selected_observation_explanations', [])
                for key in assigned:
                    rows_for_key = [r for r in candidates if isinstance(r, dict) and r.get('item_id') == key] if isinstance(candidates, list) else []
                    sub = {**observation, 'metrics': [metrics[key]]}
                    if len(rows_for_key) == 1 and not explanation_issues({'selected_observation_explanations': rows_for_key}, sub, visible):
                        accepted[key] = rows_for_key[0]
                if not explanation_issues(answer, observation, visible):
                    error_code = None
                    break
                error_code = 'invalid_response'
            except (TobyFailure, ValueError, TimeoutError) as error:
                error_code = failure_code(error)
                if error_code not in ('AI_RESPONSE_INVALID',):
                    break
        raw = answer.get('selected_observation_explanations', [])
        raw = raw if isinstance(raw, list) else []
        for key in assigned:
            candidates = [accepted[key]] if key in accepted else []
            sub = {**observation, 'metrics':[metrics[key]]}
            if len(candidates) == 1 and not explanation_issues({'selected_observation_explanations': candidates}, sub, visible):
                explanations[key] = {k: candidates[0][k] for k in ('item_id','status','deviation_role','explanation','supporting_event_ids','counter_event_ids')}
                explanations[key]['review_status'] = 'reviewed'
            else:
                budget_limited = error_code in ('call_budget', 'time_budget', 'TOKEN_BUDGET_EXCEEDED', 'EVIDENCE_BUDGET_EXCEEDED')
                explanations[key] = _unknown(key, 'not_reviewed' if budget_limited else 'failed',
                    '요청 예산 내에 이 항목을 검토하지 못했습니다.' if budget_limited else
                    '이 항목의 AI 응답을 확인하지 못했습니다. 계산된 편차는 유지합니다.')
        records.append(dict(item_ids=assigned, status='reviewed' if all(explanations[k]['review_status']=='reviewed' for k in assigned) else 'partial', reason=error_code))
        offset += len(assigned)
        # Publish only actually visible calculation evidence or accepted claims.
        cited = {eid for key in assigned for eid in metrics[key]['evidence_event_ids'] if eid in visible_union}
        cited.update(eid for key in assigned for field in ('supporting_event_ids','counter_event_ids') for eid in explanations[key][field])
        for eid in sorted(cited-source_ids):
            row = tools.db.execute('SELECT source_file,source_line,module,ts FROM events WHERE id=?', (eid,)).fetchone()
            if row:
                result['sources'].append(dict(event_id=eid, source_file=row[0], source_line=row[1], source_module=row[2], ts=row[3]))
                source_ids.add(eid)
        if error_code in ('AI_AUTH_FAILED','AI_MODEL_NOT_FOUND','AI_CONNECTION_FAILED','AI_TIMEOUT','AI_SERVER_ERROR','AI_RATE_LIMITED'):
            stop_reason = error_code
            break
    for key in plan['order']:
        explanations.setdefault(key, _unknown(key, 'not_reviewed', '전체 분석 예산 내에 AI 검토를 진행하지 못했습니다. 정상이라는 뜻은 아닙니다.'))
    # The original full facts stay in the BE incident and private audit. Keep
    # completed items visible first when the response display bound is reached.
    display = sorted(plan['order'], key=lambda key: explanations[key]['review_status'] != 'reviewed')[:MAX_DISPLAY_ITEMS]
    selected = deepcopy(plan['full'])
    while display and len(json.dumps({'metrics': [metrics[k] for k in display],
            'explanations': [explanations[k] for k in display]}, ensure_ascii=False).encode('utf-8')) > 350_000:
        display.pop()
        stop_reason = 'response_display_budget'
    selected['metrics'] = [metrics[key] for key in display]
    selected['items_truncated'] = len(display) != len(metrics)
    reviewed = sum(e['review_status']=='reviewed' for e in explanations.values())
    failed = sum(e['review_status']=='failed' for e in explanations.values())
    if stop_reason == 'completed':
        if len(metrics)-reviewed-failed:
            stop_reason = 'evidence_budget'
        elif failed:
            stop_reason = 'partial_responses'
    selected['batch_summary'] = dict(total_items=len(metrics), displayed_items=len(display), group_count=len(plan['groups']),
        reviewed_items=reviewed, failed_items=failed, not_reviewed_items=len(metrics)-reviewed-failed,
        extra_calls=calls, stop_reason=stop_reason)
    for metric in selected['metrics']:
        kept = [eid for eid in metric['evidence_event_ids'] if eid in source_ids]
        metric['evidence_truncated'] |= len(kept) != len(metric['evidence_event_ids'])
        metric['evidence_event_ids'] = kept
    kept = [eid for eid in selected['evidence_event_ids'] if eid in source_ids]
    selected['evidence_truncated'] |= len(kept) != len(selected['evidence_event_ids'])
    selected['evidence_event_ids'] = kept
    result['selected_observation'] = selected
    result['answer']['selected_observation_explanations'] = [explanations[key] for key in display]
    result['deviation_batches'] = records
    result['final_input_raw_event_ids'] = sorted(visible_union)
    result['api_calls'] = CALL_USAGE.copy()
    result['answer'].setdefault('limitations', []).append(
        f'편차 {len(metrics)}개 중 AI 설명 검증 {reviewed}개, 응답 미확인 {failed}개, 미검토 {len(metrics)-reviewed-failed}개입니다. 묶음은 동일 원인이나 복구를 확정하지 않습니다. 추가 묶음은 항목별 설명이며 대표 원인 후보와 조사 위치를 다시 선정하지 않습니다.')
    return result
