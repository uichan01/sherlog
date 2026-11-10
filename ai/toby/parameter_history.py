"""Summarize a requested measurement history without declaring causality.

References follow each event's own Recipe/Step. Different identifiers, units
or (without identifiers) execution instances are never merged into a series.
"""
from __future__ import annotations

import json
from bisect import bisect_right


def series_identity(event: dict) -> dict:
    # Local import avoids the tools -> history -> tools inheritance cycle.
    from .parallel_evidence_tools import identifiers
    pairs = identifiers(event['message'])
    return ({'identifiers': dict(sorted(pairs))} if pairs else
            {'execution_id': event['execution_id'], 'identity_not_recorded': True} if event['execution_id'] is not None else
            {'event_id': event['id'], 'identity_not_recorded': True})


def identity_key(identity: dict) -> str:
    return json.dumps(identity, sort_keys=True, ensure_ascii=False)


def deviation_episodes(points: list[dict]) -> list[dict]:
    """Runs of observed outside samples, not a claim about unlogged intervals."""
    episodes, current, signature = [], [], None

    def close(reason, return_id=None):
        if not current:
            return
        low, high = min(current, key=lambda p:p['value']), max(current, key=lambda p:p['value'])
        episodes.append(dict(first_event_id=current[0]['event_id'], last_event_id=current[-1]['event_id'],
            minimum_event_id=low['event_id'], maximum_event_id=high['event_id'],
            minimum=low['value'], maximum=high['value'], observed_readings=len(current),
            end_reason=reason, return_event_id=return_id))
        current.clear()

    for point in points:
        identity = (point.get('execution_id'), point.get('step_id'), point.get('normal_min'), point.get('normal_max'))
        if current and (identity != signature[:4] or point.get('execution_id') is None):
            close('execution_or_reference_changed')
        if current and point.get('recovery_before_event_id') is not None:
            close('recorded_recovery_boundary', point['recovery_before_event_id'])
        if point['state'] != 'outside':
            close('numeric_return' if point['state']=='within' else 'reference_unknown',
                  point['event_id'] if point['state']=='within' else None)
            signature = None
            continue
        new_signature = (*identity, point['value'] < point.get('normal_min', point['value']))
        if current and (new_signature != signature or point.get('execution_id') is None):
            close('execution_reference_or_direction_changed')
        current.append(point)
        signature = new_signature
    close('observed_range_end')
    return episodes


def summarize_history(tools, rows: list, metric: str, module: str, scope: str) -> tuple[dict, list[int]]:
    """Return bounded series summaries and raw checkpoints to preserve first.

    A return to the selected reference range is only a numeric observation;
    it is not a Ready signal or proof of equipment recovery.
    """
    groups = {}
    before_incident = [row for row in rows if row['ts'] <= tools.anchor['ts']]
    for row in before_incident:
        identity = series_identity(row)
        comparisons = tools.normal_comparisons(row)
        for value in comparisons:
            if value['metric'] != metric:
                continue
            key = (identity_key(identity), value['unit'])
            point = dict(event_id=row['id'], ts=row['ts'], value=value['value'],
                         step_id=row['step_id'], execution_id=row['execution_id'],
                         normal_min=value['normal_min'], normal_max=value['normal_max'],
                         state='outside' if value['outside_normal_range'] else 'within')
            groups.setdefault(key, dict(identity=identity, unit=value['unit'], points=[]))['points'].append(point)
        # Missing references are explicit unknowns, never normal readings.
        compared = {(v['metric'], v['unit']) for v in comparisons}
        for reading in tools.db.execute('SELECT metric,value,unit FROM readings WHERE event_id=?', (row['id'],)):
            if reading['metric'] != metric or (metric, reading['unit']) in compared:
                continue
            key = (identity_key(identity), reading['unit'])
            point = dict(event_id=row['id'], ts=row['ts'], value=reading['value'],
                         step_id=row['step_id'], execution_id=row['execution_id'], state='unknown_reference')
            groups.setdefault(key, dict(identity=identity, unit=reading['unit'], points=[]))['points'].append(point)

    from .parallel_evidence_tools import is_recovery
    recovery_by_identity = {}
    if before_incident:
        for row in tools.db.execute('''SELECT * FROM events WHERE pm=? AND module=?
                AND ts BETWEEN ? AND ? ORDER BY ts,id''',
                (tools.anchor['pm'], module, min(r['ts'] for r in before_incident), tools.anchor['ts'])):
            if is_recovery(row['message']) and row['execution_id'] is not None:
                key = (identity_key(series_identity(row)), row['execution_id'])
                recovery_by_identity.setdefault(key, []).append((row['ts'], row['id']))
    summaries = []
    for group in groups.values():
        points = sorted(group.pop('points'), key=lambda p: (p['ts'], p['event_id']))
        for previous, point in zip(points, points[1:]):
            markers = recovery_by_identity.get((identity_key(group['identity']), point['execution_id']), [])
            index = bisect_right(markers, (previous['ts'], previous['event_id']))
            if (previous['execution_id'] == point['execution_id'] and index < len(markers)
                    and markers[index] <= (point['ts'], point['event_id'])):
                point['recovery_before_event_id'] = markers[index][1]
        outside = [p for p in points if p['state'] == 'outside']
        first_out = outside[0] if outside else None
        position = points.index(first_out) if first_out else len(points)
        earlier = points[:position]
        returned = [p for p in points[position + 1:] if p['state'] == 'within']
        first_return = returned[0] if returned else None
        later_out = ([p for p in points[points.index(first_return) + 1:] if p['state'] == 'outside']
                     if first_return else [])
        checkpoints = dict(first=points[0], last=points[-1], first_outside=first_out,
                           preceding_sample=earlier[-1] if earlier else None,
                           first_return_within=first_return, last_return_within=returned[-1] if returned else None,
                           first_reexit=later_out[0] if later_out else None,
                           minimum=min(points, key=lambda p: p['value']),
                           maximum=max(points, key=lambda p: p['value']))
        episodes = deviation_episodes(points)
        shown_episodes = episodes if len(episodes) <= 4 else episodes[:2]+episodes[-2:]
        episode_ids = [eid for episode in shown_episodes for key in
                       ('first_event_id','last_event_id','minimum_event_id','maximum_event_id','return_event_id')
                       if (eid := episode.get(key)) is not None]
        summaries.append(dict(**group, observed_readings=len(points), outside_readings=len(outside),
                              unknown_reference_readings=sum(p['state'] == 'unknown_reference' for p in points),
                              start_ts=points[0]['ts'], end_ts=points[-1]['ts'], checkpoints=checkpoints,
                              episodes=shown_episodes, episode_count=len(episodes), omitted_episodes=len(episodes)-len(shown_episodes),
                              required_raw_event_ids=list(dict.fromkeys([*(p['event_id'] for p in checkpoints.values() if p), *episode_ids])),
                              onset_is_observed_sample_not_physical_onset=True,
                              numeric_return_is_not_equipment_recovery=True))
    # Prioritize observed deviations, while reporting omitted series explicitly.
    summaries.sort(key=lambda s: (not s['outside_readings'], s['start_ts'], identity_key(s['identity']), s['unit']))
    selected = summaries[:8]
    # Summary metadata must leave room for raw checkpoints in the tool packet.
    while len(selected) > 1 and len(json.dumps(selected, ensure_ascii=False)) > 11000:
        selected.pop()
    required = list(dict.fromkeys(eid for series in selected for eid in series['required_raw_event_ids']))
    return dict(version='parameter-history-v2', module=module, metric=metric, scope=scope,
                process_id=tools.process_id, investigated_until=tools.anchor['ts'],
                observed_start=before_incident[0]['ts'] if before_incident else None,
                observed_end=before_incident[-1]['ts'] if before_incident else None,
                scope_is_recorded_data_only=True, series=selected,
                omitted_series=max(0, len(summaries) - len(selected)),
                rows_after_incident_excluded=len(rows) - len(before_incident)), required
