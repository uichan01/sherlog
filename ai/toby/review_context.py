"""Carry observed search evidence into the cross-execution review.

Only already retrieved rows are added as new signals. Matching identifiers
and sample-range comparisons are observations, never causal decisions.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
import json

from .incident_analyzer import _compact_history
from .llm_tools import event_dict
from .parallel_evidence_analyzer import _followup_input
from .parallel_evidence_tools import identifiers, is_recovery


def _representatives(rows, limit=6):
    groups = defaultdict(list)
    for row in sorted(rows, key=lambda r: (r['ts'], r['id'])):
        groups[(row['step_id'], row['kind'])].append(row)
    ordered = [group[0] for group in groups.values()]
    ordered += [group[-1] for group in groups.values()]
    ordered += sorted(rows, key=lambda r: (r['ts'], r['id']))
    unique = {row['id']: row for row in ordered}
    return sorted(list(unique.values())[:limit], key=lambda r: (r['ts'], r['id']))


def build_review_input(tools, result: dict, *, max_chars=52000, max_raw=80) -> dict:
    base = _followup_input(tools, result['answer'])
    observations = {item['execution_id']: deepcopy(item) for item in base.pop('parallel_candidates')}
    original_ids = set(observations)
    known = {row['id']: row for row in base['raw_events']}
    # These rows were actually returned during this analysis, not selected by
    # an evaluator or searched in the database using a hidden target.
    for entry in result.get('trace', []):
        for output in entry.get('tool_results', []):
            known.update((row['id'], row) for row in output.get('result', {}).get('raw_events', []))
    memory = result.get('search_memory') or {}
    known.update((row['id'], row) for row in memory.get('raw_events', []))
    focused = {item['focus_execution_id'] for item in observations.values()}
    for finding in result['answer'].get('findings', []):
        if finding.get('incident_relation') == 'direct_log_link':
            row = tools.db.execute('SELECT * FROM events WHERE id=?', (finding.get('event_id'),)).fetchone()
            if row and row['execution_id'] is not None and row['kind'] in ('error', 'alarm'):
                focused.add(row['execution_id'])
    focus_rows = [row for row in known.values() if row.get('execution_id') in focused
                  and row.get('process_id') == tools.process_id and row['ts'] <= tools.anchor['ts']]
    model_signals = {f.get('event_id') for f in result['answer'].get('findings', [])
                     if f.get('incident_relation') in ('plausible', 'direct_log_link')}
    grouped = defaultdict(list)
    comparisons = {}
    for row in known.values():
        eid = row.get('execution_id')
        if (eid is None or eid in focused or row.get('process_id') != tools.process_id
                or row.get('pm') != tools.anchor['pm'] or row['ts'] > tools.anchor['ts']):
            continue
        comparisons[row['id']] = tools.normal_comparisons(row)
        numeric_signal = any(item['outside_normal_range'] for item in comparisons[row['id']])
        if not is_recovery(row['message']) and (row['kind'] in ('error', 'alarm', 'warning')
                or numeric_signal or row['id'] in model_signals):
            grouped[eid].append(row)

    omitted_executions = []
    # Preserve existing review targets; add observed earlier executions too.
    for eid, rows in sorted(grouped.items(), key=lambda item: (min(r['ts'] for r in item[1]), item[0])):
        if eid not in observations and len(observations) >= 8:
            omitted_executions.append(eid)
            continue
        candidates = _representatives(rows)
        pairs = set().union(*(identifiers(row['message']) for row in candidates))
        focus_id = observations.get(eid, {}).get('focus_execution_id')
        if focus_id is None:
            linked = [row for row in focus_rows if identifiers(row['message']) & pairs]
            if not linked:
                # No automatic candidate admission based on time overlap.
                continue
            focus_id = sorted(linked, key=lambda r: (r['kind'] not in ('error', 'alarm'), r['ts']))[0]['execution_id']
        relevant_focus = [row for row in focus_rows if row['execution_id'] == focus_id]
        links = []
        for row in candidates:
            for focus in sorted(relevant_focus, key=lambda r: (r['kind'] not in ('error', 'alarm'), r['ts'])):
                for key, value in sorted(identifiers(row['message']) & identifiers(focus['message'])):
                    links.append(dict(key=key, value=value, parallel_event_id=row['id'], focus_event_id=focus['id'],
                                      basis='same_identifier_in_two_log_messages_not_causal_proof'))
        focus_pairs = set().union(*(identifiers(row['message']) for row in relevant_focus))
        differences = []
        for key in sorted({key for key, _ in pairs} & {key for key, _ in focus_pairs}):
            left = {value for name, value in pairs if name == key}
            right = {value for name, value in focus_pairs if name == key}
            if not left & right:
                differences.append(dict(key=key, parallel_values=sorted(left), focus_values=sorted(right),
                                        basis='different_identifiers_do_not_link_requests'))
        recoveries = {r['event_id']: r for r in observations.get(eid, {}).get('recovery_observations', [])}
        for row in known.values():
            if (row.get('execution_id') == eid and row['ts'] >= candidates[0]['ts']
                    and row['ts'] <= tools.anchor['ts'] and is_recovery(row['message'])):
                row_pairs = identifiers(row['message'])
                if row_pairs & pairs or not row_pairs:
                    recoveries[row['id']] = dict(event_id=row['id'], basis=(
                        'same_identifier' if row_pairs & pairs else 'same_execution_only'))
        observations[eid] = dict(execution_id=eid, module=candidates[0]['module'], focus_execution_id=focus_id,
                                signal_event_ids=[r['id'] for r in candidates], shared_identifier_links=links[:12],
                                different_identifiers=differences, recovery_observations=list(recoveries.values()),
                                omitted_observed_signals=len(rows)-len(candidates),
                                causal_relation='not_determined_by_backend')

    required = {result['answer'].get('primary_event_id')}
    for item in observations.values():
        required.update(item['signal_event_ids'])
        required.update(row['event_id'] for row in item['recovery_observations'])
        for link in item['shared_identifier_links']:
            required.update((link['parallel_event_id'], link['focus_event_id']))
    required.discard(None)
    if required - set(known):
        raise ValueError('Review references missing observed raw events')
    optional = [r for r in memory.get('raw_events', []) if r['id'] not in required]
    optional += [r for r in base['raw_events'] if r['id'] not in required]
    optional = list({r['id']: r for r in optional}.values())
    memory_metadata = {key: value for key, value in memory.items() if key != 'raw_events'}
    base.update(observed_parallel_executions=list(observations.values()), search_memory=memory_metadata,
                search_history=_compact_history(result.get('search_history') or [], max_chars=4000),
                normal_source=tools.normal.get('source'), normal_source_policy=tools.normal.get('source_policy'),
                instruction='Assess abnormality separately from incident relevance and physical causation. '
                            'Use retained search evidence and condition-matched normal comparisons; '
                            'missing pages do not establish absence of recovery or the true onset.',
                review_coverage=dict(complete_coverage=False, input_observed_raw_count=len(known),
                                     added_execution_ids=sorted(set(observations)-original_ids),
                                     omitted_execution_ids=omitted_executions))
    while True:
        rows = [known[eid] for eid in required] + optional
        base['raw_events'] = sorted(rows, key=lambda r: (r['ts'], r['id']))
        base['normal_comparisons'] = [c for row in rows for c in tools.normal_comparisons(row)]
        base['review_coverage']['omitted_raw_count'] = len(known)-len(rows)
        if len(rows) <= max_raw and len(json.dumps(base, ensure_ascii=False)) <= max_chars:
            return base
        if optional:
            optional.pop()
        else:
            raise ValueError('review_evidence_budget_exceeded: partition incident evidence')
