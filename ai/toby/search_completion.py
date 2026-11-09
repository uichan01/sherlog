"""Check unfinished investigation work, not correctness of a causal answer.

Only already exposed raw events create obligations. No hidden anomaly scan,
fixture truth, minimum tool count or automatic cause selection is used here.
"""
from __future__ import annotations

from .parameter_history import identity_key, series_identity


VERSION = 'observed-history-completion-v1'


def check_completion(tools, initial: dict, trace: list[dict]) -> dict:
    if not callable(getattr(tools, 'normal_comparisons', None)):
        return dict(version=VERSION, pending=[], pending_count=0, reviewed_series=0)
    from .parallel_evidence_tools import identifiers
    known = {r['id']: r for r in [initial['anchor'], *initial.get('protected_raw_events', []),
                                  *initial.get('boundary_events', [])]}
    histories = []
    for turn in trace:
        for output in turn.get('presented_tool_results', turn.get('tool_results', [])):
            if output.get('error'):
                continue
            result = output.get('result', {})
            known.update((r['id'], r) for r in result.get('raw_events', []))
            review = result.get('summary', {}).get('parameter_history')
            if review and output.get('request', {}).get('tool') == 'get_parameter_history':
                histories.append(review)
    focus = [r for r in known.values() if r.get('process_id') == tools.process_id
             and r.get('pm') == tools.anchor['pm'] and r['ts'] <= tools.anchor['ts']
             and (r.get('kind') in ('error', 'alarm') or r['id'] == tools.anchor['id'])]
    obligations = {}
    for row in sorted(known.values(), key=lambda r: (r['ts'], r['id'])):
        if (row.get('process_id') != tools.process_id or row.get('pm') != tools.anchor['pm']
                or row['ts'] > tools.anchor['ts']):
            continue
        row_ids = dict(identifiers(row['message']))
        linked = None
        for event in focus:
            if row['id'] == event['id']:
                linked = (event, 'same_event'); break
            event_ids = dict(identifiers(event['message']))
            common = row_ids.keys() & event_ids.keys()
            # A shared request with a conflicting channel is not enough.
            if any(row_ids[key] != event_ids[key] for key in common):
                continue
            if common:
                linked = (event, 'shared_recorded_identifier'); break
            if row.get('execution_id') is not None and row['execution_id'] == event.get('execution_id'):
                linked = (event, 'same_execution'); break
        if linked is None:
            continue
        for comparison in tools.normal_comparisons(row):
            if not comparison['outside_normal_range']:
                continue
            identity = series_identity(row)
            key = (row['module'], comparison['metric'], comparison['unit'], identity_key(identity))
            obligations.setdefault(key, dict(module=key[0], metric=key[1], unit=key[2], identity=identity,
                                             observed_event_id=row['id'], related_event_id=linked[0]['id'],
                                             search_relevance_basis=linked[1], causal_relation='not_determined'))
    pending, reviewed = [], 0
    for key, obligation in obligations.items():
        matched = None
        for history in histories:
            if (history.get('version') not in ('parameter-history-v1', 'parameter-history-v2') or history.get('process_id') != tools.process_id
                    or history.get('investigated_until', '') < tools.anchor['ts']
                    or (history.get('module'), history.get('metric')) != key[:2]):
                continue
            matched = next((s for s in history.get('series', []) if s['unit'] == key[2]
                            and identity_key(s['identity']) == key[3]), matched)
        if matched is not None and set(matched['required_raw_event_ids']) <= known.keys():
            reviewed += 1
            continue
        missing_ids = sorted(set(matched['required_raw_event_ids']) - known.keys()) if matched else []
        pending.append(dict(**obligation, missing_raw_event_ids=missing_ids,
                            question=('요약한 전환점의 원문을 아직 확인하지 않았습니다.' if matched else
                                      '관측한 이탈의 이전 값, 정상 범위 복귀·재이탈 및 사건 전 마지막 상태를 확인해야 합니다.'),
                            suggested_tool='open_events' if matched else 'get_parameter_history'))
    return dict(version=VERSION, pending=pending[:6], pending_count=len(pending),
                omitted_pending=max(0, len(pending) - 6), reviewed_series=reviewed,
                basis='visible_raw_events_only', causal_correctness_verified=False)
