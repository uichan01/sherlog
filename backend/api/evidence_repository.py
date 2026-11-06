"""Resolve applied baselines through frozen choices and actually included samples."""
import json

from analysis.ordering import ts_micros
from api.catalog_paging import digest
from api.errors import ApiError
from api.event_models import EventRecord
from api.event_repository import event_row, restore_event
from api.evidence_models import BaselineEvidence, BaselineStatistic
from api.execution_repository import ExecutionResolver, ancestors, nearest_process


def invalid_baseline():
    raise ApiError(409, 'BASELINE_SCOPE_MISMATCH', '적용 정상 기준과 포함 표본의 출처·호환성을 확인하세요.')


# -372: analyses deleted while they were training samples (detach_baselines). The immutable metrics still cite them
# (item refs, per-item exclusions), and before -372 a cited job could not be deleted, so a missing one is a deleted sample.
# shortcut: a deleted job whose only rows were excluded samples, or whose parameter refs were all cut at 400, is not
# cited and so not counted; store detached rows (schema change) if that count must be exact.
DELETED_REF = "ref.key='job_id' AND NOT EXISTS (SELECT 1 FROM analysis_job AS j WHERE j.job_id=ref.value)"


def deleted_sample_jobs(unit, baseline_id):
    return [r['job_id'] for r in unit.fetchall('SELECT DISTINCT ref.value AS job_id FROM normal_baseline AS b,'
        f'json_tree(b.metrics_json) AS ref WHERE b.baseline_id=? AND {DELETED_REF} ORDER BY 1', (baseline_id,))]


def without_deleted(items, deleted):
    """Stored items with the deleted samples' citations dropped (their file/line can no longer be opened)."""
    return [{**v, 'sample_refs': [r for r in v['sample_refs'] if r['job_id'] not in deleted]} for v in items]


def execution_scope(unit, job_id, execution_id):
    if execution_id is None:
        return None, None
    chains = ancestors(unit, job_id, [execution_id])
    chain = chains.get(execution_id, [])
    if not chain:
        invalid_baseline()
    process = nearest_process(chain)
    rows = [chain[0]]
    if process is not None and process['execution_id'] != execution_id:
        rows.append(process)
    resolver = ExecutionResolver(unit, job_id, rows)
    return resolver.restore(chain[0]), resolver.restore(process) if process is not None else None


def compatible(execution, baseline):
    return (execution is not None and execution.execution_type == 'process'
            and execution.attributes.recipe.state == 'confirmed'
            and execution.attributes.recipe.value == baseline['recipe']
            and execution.process_type == baseline['process_type'])


def applied_baseline(unit, job, config, process):
    if process is None or process.baseline_id is None:
        return None
    baseline = unit.fetchone('SELECT *,length(metrics_json) AS size FROM normal_baseline WHERE baseline_id=?', (process.baseline_id,))
    if (baseline is None or baseline['size'] > 1024*1024
            or baseline['profile_version'] != job['profile_version'] or baseline['module_id'] != job['module_id']
            or not compatible(process, baseline)):
        invalid_baseline()
    if not any((c.get('baseline_id'), c.get('recipe'), c.get('process_type')) ==
               (baseline['baseline_id'], baseline['recipe'], baseline['process_type']) for c in config.get('baselines', [])):
        invalid_baseline()
    metrics = json.loads(baseline['metrics_json'])
    if metrics.get('rules_version') != config['policy']['rules_version']:
        invalid_baseline()
    samples = unit.fetchall('SELECT job_id,execution_id,included,reason FROM baseline_execution WHERE baseline_id=? ORDER BY job_id,execution_id LIMIT 201', (process.baseline_id,))
    included = {(s['job_id'], s['execution_id']) for s in samples if s['included'] == 1}
    deleted = deleted_sample_jobs(unit, process.baseline_id)  # -372: values stay, their raw lines are gone
    if (not included and not deleted) or len(samples) > 200 or (job['job_id'], process.execution_id) in included:
        invalid_baseline()
    try:
        items = [BaselineStatistic.model_validate(v) for v in without_deleted(metrics['items'], deleted)]
        if not items or len(items) > 200 or len({(v.key, v.occurrence) for v in items}) != len(items):
            invalid_baseline()
        if any(v.min > v.max or v.lower > v.upper or (not deleted and v.sample_count > len(included)) for v in items):
            invalid_baseline()
    except (ValueError, TypeError, KeyError):
        invalid_baseline()
    sample_rows = {}
    for sample_job, execution_id in sorted(included):
        source = unit.fetchone('SELECT status,profile_version,module_id,config_json FROM analysis_job WHERE job_id=?', (sample_job,))
        sample, _ = execution_scope(unit, sample_job, execution_id)
        if (source is None or source['status'] != 'completed' or source['profile_version'] != baseline['profile_version']
                or source['module_id'] != baseline['module_id'] or json.loads(source['config_json']).get('mode') != 'full'
                or not compatible(sample, baseline)):
            invalid_baseline()
        sample_rows[(sample_job, execution_id)] = sample
    refs = {}
    for item in items:
        for citation in item.sample_refs:
            key = citation.job_id, citation.event_id
            old = refs.get(key)
            if old is not None and ((old.source_root, old.source_file, old.line_no) !=
                    (citation.source_root, citation.source_file, citation.line_no)
                    or ((old.ts is None) != (citation.ts is None))
                    or (old.ts is not None and ts_micros(old.ts) != ts_micros(citation.ts))):
                invalid_baseline()
            refs[key] = citation
    if len(refs) > 1000:
        invalid_baseline()
    evidence = []
    for (source_job, event_id), citation in sorted(refs.items()):
        row = event_row(unit, source_job, event_id)
        event = restore_event(row)
        allowed = False
        if row['execution_id'] is not None:
            chains = ancestors(unit, source_job, [row['execution_id']])
            allowed = any((source_job, r['execution_id']) in included for r in chains.get(row['execution_id'], []))
        if not allowed:
            allowed = any(sj == source_job and event_id in (sample.start_event_id, sample.end_event_id)
                          for (sj, _), sample in sample_rows.items())
        if not allowed and event.event_type == 'param':  # -186: parameter items cite lines in the process window
            moment = ts_micros(event.ts)
            allowed = moment is not None and any(
                sj == source_job and ts_micros(sample.start_ts) is not None and ts_micros(sample.end_ts) is not None
                and ts_micros(sample.start_ts) <= moment <= ts_micros(sample.end_ts)
                for (sj, _), sample in sample_rows.items())
        if (not allowed or (citation.source_root, citation.source_file, citation.line_no) != (event.source_root, event.source_file, event.line_no)
                or ((citation.ts is None) != (event.ts is None))
                or (citation.ts is not None and (ts_micros(citation.ts) is None or ts_micros(citation.ts) != ts_micros(event.ts)))):
            invalid_baseline()
        evidence.append(dict(role='comparison', record=EventRecord(job_id=source_job, file_id=row['file_id'], execution_id=row['execution_id'], event=event)))
    return BaselineEvidence(**{k: baseline[k] for k in ('baseline_id', 'version', 'profile_version', 'module_id', 'recipe', 'process_type')},
        rules_version=metrics['rules_version'], items=items,
        included_samples=[dict(job_id=j, execution_id=e) for j, e in sorted(included)], deleted_sample_jobs=deleted,
        evidence=evidence,
        source_fingerprint=digest([baseline, samples, [s.model_dump() for s in sample_rows.values()]]))
