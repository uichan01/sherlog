"""Resolve applied baselines through frozen choices and actually included samples."""
import json

from analysis.ordering import ts_micros
from api.catalog_paging import digest
from api.errors import ApiError
from api.models import ErrorDetail
from api.event_models import EventRecord
from api.event_repository import event_row, restore_event
from api.evidence_models import BaselineEvidence, BaselineStatistic
from api.execution_repository import ExecutionResolver, ancestors, nearest_process


# -608: one sentence for ~15 different checks hid the real one (a 5-sensor baseline was reported as an origin problem).
# Each check says what it found; `baseline.check` carries the same code for the copied error details.
CHECKS = {
    'execution_missing': ('이 사건의 공정 실행 기록을 찾지 못해 정상 기준 근거를 붙일 수 없습니다.',
                          '분석 결과가 바뀌었을 수 있습니다. 결과를 다시 열거나 다시 분석하세요.'),
    'baseline_missing': ('이 공정에 적용한 정상 기준을 찾을 수 없습니다.', '기준을 다시 만들고 그 기준으로 다시 분석하세요.'),
    'baseline_too_large': ('정상 기준 데이터가 1MiB를 넘어 AI 근거로 쓸 수 없습니다.', '항목 수를 줄인 기준을 만들어 다시 분석하세요.'),
    'profile_or_module': ('적용한 정상 기준의 파싱 기준 또는 모듈이 이 분석과 다릅니다.',
                          '같은 모듈·파싱 기준으로 만든 기준을 골라 다시 분석하세요.'),
    'recipe_or_type': ('이 공정의 레시피 또는 공정 종류(PROC·POST)가 정상 기준과 다르거나 확정되지 않았습니다.',
                       '레시피가 확인된 공정에 같은 레시피의 기준을 적용하세요.'),
    'not_chosen': ('이 분석을 시작할 때 고른 정상 기준 목록에 이 기준이 없습니다.', '기준을 골라 다시 분석하세요.'),
    'rules_version': ('정상 기준을 만든 판정 규칙 버전과 이 분석의 판정 규칙 버전이 다릅니다.',
                      '같은 버전에서 기준을 다시 만들고 다시 분석하세요.'),
    'no_samples': ('정상 기준에 포함된 표본 공정이 없습니다.', '표본을 담아 기준을 다시 만드세요.'),
    'too_many_samples': ('정상 기준의 표본이 200개를 넘습니다.', '표본을 200개 이하로 담아 기준을 다시 만드세요.'),
    'self_sample': ('이 공정이 적용한 정상 기준의 학습 표본이어서 자기 자신과 비교하게 됩니다.',
                    '이 공정을 뺀 기준이나 다른 날로 만든 기준을 골라 다시 분석하세요.'),
    'items_invalid': ('정상 기준의 통계 항목이 올바르지 않습니다.', '기준을 다시 만드세요.'),
    'sample_analysis': ('정상 기준의 표본 분석 가운데 완료되지 않았거나 파싱 기준·모듈·분석 범위가 다른 것이 있습니다.',
                        '표본 분석을 확인하고 기준을 다시 만드세요.'),
    'citation': ('정상 기준이 인용한 표본 원문 줄이 지금 저장된 분석 결과와 맞지 않습니다.',
                 '표본 분석이 다시 저장됐을 수 있습니다. 기준을 다시 만드세요.'),
}
# Citations an applied baseline carries into AI evidence. The model is never sent them (Toby gets the statistics
# only); they let an answer cite a training line. Statistics always use every value.
MAX_CITATIONS = 1000


def invalid_baseline(check):
    message, action = CHECKS[check]
    raise ApiError(409, 'BASELINE_SCOPE_MISMATCH', message, action=action,
                   details=[ErrorDetail(field='baseline.check', reason=check)])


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
        invalid_baseline('execution_missing')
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
    if baseline is None:
        invalid_baseline('baseline_missing')
    if baseline['size'] > 1024*1024:
        invalid_baseline('baseline_too_large')
    if baseline['profile_version'] != job['profile_version'] or baseline['module_id'] != job['module_id']:
        invalid_baseline('profile_or_module')
    if not compatible(process, baseline):
        invalid_baseline('recipe_or_type')
    if not any((c.get('baseline_id'), c.get('recipe'), c.get('process_type')) ==
               (baseline['baseline_id'], baseline['recipe'], baseline['process_type']) for c in config.get('baselines', [])):
        invalid_baseline('not_chosen')
    metrics = json.loads(baseline['metrics_json'])
    if metrics.get('rules_version') != config['policy']['rules_version']:
        invalid_baseline('rules_version')
    samples = unit.fetchall('SELECT job_id,execution_id,included,reason FROM baseline_execution WHERE baseline_id=? ORDER BY job_id,execution_id LIMIT 201', (process.baseline_id,))
    included = {(s['job_id'], s['execution_id']) for s in samples if s['included'] == 1}
    deleted = deleted_sample_jobs(unit, process.baseline_id)  # -372: values stay, their raw lines are gone
    if not included and not deleted:
        invalid_baseline('no_samples')
    if len(samples) > 200:
        invalid_baseline('too_many_samples')
    if (job['job_id'], process.execution_id) in included:
        invalid_baseline('self_sample')
    try:
        items = [BaselineStatistic.model_validate(v) for v in without_deleted(metrics['items'], deleted)]
        if not items or len(items) > 200 or len({(v.key, v.occurrence) for v in items}) != len(items):
            invalid_baseline('items_invalid')
        if any(v.min > v.max or v.lower > v.upper or (not deleted and v.sample_count > len(included)) for v in items):
            invalid_baseline('items_invalid')
    except (ValueError, TypeError, KeyError):
        invalid_baseline('items_invalid')
    # -608: a 5-sensor baseline cites 1,264 lines (up to 400 per item at creation) and was refused outright. Keep an
    # even share per item instead; at most MAX_CITATIONS in all, so the check below always holds.
    share = MAX_CITATIONS // len(items)
    items = [v.model_copy(update={'sample_refs': v.sample_refs[:share]}) for v in items]
    sample_rows = {}
    for sample_job, execution_id in sorted(included):
        source = unit.fetchone('SELECT status,profile_version,module_id,config_json FROM analysis_job WHERE job_id=?', (sample_job,))
        sample, _ = execution_scope(unit, sample_job, execution_id)
        if (source is None or source['status'] != 'completed' or source['profile_version'] != baseline['profile_version']
                or source['module_id'] != baseline['module_id'] or json.loads(source['config_json']).get('mode') != 'full'
                or not compatible(sample, baseline)):
            invalid_baseline('sample_analysis')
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
                invalid_baseline('citation')
            refs[key] = citation
    assert len(refs) <= MAX_CITATIONS  # the even share above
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
            invalid_baseline('citation')
        evidence.append(dict(role='comparison', record=EventRecord(job_id=source_job, file_id=row['file_id'], execution_id=row['execution_id'], event=event)))
    return BaselineEvidence(**{k: baseline[k] for k in ('baseline_id', 'version', 'profile_version', 'module_id', 'recipe', 'process_type')},
        rules_version=metrics['rules_version'], items=items,
        included_samples=[dict(job_id=j, execution_id=e) for j, e in sorted(included)], deleted_sample_jobs=deleted,
        evidence=evidence,
        source_fingerprint=digest([baseline, samples, [s.model_dump() for s in sample_rows.values()]]))
