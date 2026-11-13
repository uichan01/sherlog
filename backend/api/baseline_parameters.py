"""Discover only parameters accepted by the same stored-sample baseline calculation."""
from api.baseline_models import BaselineParameters
from api.baseline_service import MAX_EVENTS, reject
from api.profile_repository import load_profile, row_for
from api.settings_service import find_module


def discover(service, unit, body, settings):
    module = find_module(settings, body.module_id)
    profile = load_profile(row_for(unit, body.profile_version))
    if profile.status != 'approved':
        reject('PROFILE_NOT_APPROVED', 'profile_version', 'approved_required')
    remaining, found = MAX_EVENTS, {}
    for sample in sorted(body.samples, key=lambda s: (s.job_id, s.execution_id)):
        if not sample.included:
            continue
        observations, rows = service._sample(unit, sample, body, module.pm, remaining, profile=profile, parameters=True)
        remaining -= len(rows)
        raw = {row['event_id']: row for row in rows}
        for observation in observations:
            if observation.kind != 'parameter' or observation.value is None or not observation.value.is_finite():
                continue
            entry = found.setdefault(observation.key, dict(units=set(), samples=set(), count=0, refs={}))
            entry['units'].add(observation.unit)
            entry['samples'].add((sample.job_id, sample.execution_id))
            entry['count'] += 1
            for event_id in observation.event_ids:
                if len(entry['refs']) >= 3:
                    break
                row = raw[event_id]
                entry['refs'][(sample.job_id, event_id)] = dict(job_id=sample.job_id, event_id=event_id,
                    source_root=row['source_root'], source_file=row['source_file'],
                    line_no=int(event_id.rsplit(':', 1)[1]), ts=row['ts'])
    candidates = []
    for key, entry in sorted(found.items())[:500]:
        parts = key.removeprefix('param:').split(':')
        valid_key = (key.startswith('param:') and 1 <= len(parts) <= 2 and
                     all(p.strip() == p and 0 < len(p) <= 200 and '\r' not in p and '\n' not in p for p in parts)
                     and all(0 < len(u) <= 80 and '\r' not in u and '\n' not in u for u in entry['units']))
        reason = 'invalid_key' if not valid_key else 'unit_conflict' if len(entry['units']) > 1 else None
        candidates.append(dict(key=key, units=sorted(entry['units']), sample_count=len(entry['samples']),
            observation_count=entry['count'], sample_refs=list(entry['refs'].values()),
            selectable=reason is None, reason=reason))
    return BaselineParameters(**{k: getattr(body, k) for k in ('profile_version', 'module_id', 'recipe', 'process_type')},
                              candidates=candidates, total_candidates=len(found), truncated=len(found) > 500)
