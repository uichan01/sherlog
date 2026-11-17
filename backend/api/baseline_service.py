"""Bounded stored-sample calculation and writer-atomic immutable versions."""
from bisect import bisect_right
from contextlib import contextmanager
from datetime import datetime
from itertools import accumulate
import json
import secrets
import threading
from types import SimpleNamespace

from analysis.baseline import (ItemRequest, build_items, compare, module_comparison, observe, readings, sample_reasons,
                               scope_mismatch)
from analysis.hierarchy import Execution, Hierarchy
from parsing.catalog import source_file_window
from parsing.error_dictionary import _template_of
from analysis.ordering import ts_micros
from api.baseline_models import (Baseline, BaselineComparison, BaselinePreview, BaselineSummaryPage, ModuleComparison,
                                 PatchComparison, TrainingSample)
from api.catalog_paging import CatalogPaging, digest, stale
from api.errors import ApiError
from api.event_repository import restore_event
from api.evidence_repository import DELETED_REF, deleted_sample_jobs, without_deleted
from api.execution_repository import array, budget_exceeded
from api.job_executor import alarm_files_observed
from api.job_repository import diagnostics, job_row
from api.models import ErrorDetail
from api.profile_repository import load_profile, row_for
from api.settings_service import find_module
from storage import StorageError, encode_json

SCOPE = ('profile_version', 'module_id', 'recipe', 'process_type')
MAX_EVENTS = 10000
MAX_PATCH_ROWS = 500  # incidents/alarms rows in one patch comparison (largest changes first)


def patch_rows(before, after, n_before, n_after, seen=({}, {})):
    """{key: count} x2 -> [(key, row)], row with per-process values (count / that side's process count).

    n_* = {'process': all, 'proc': PROC, 'post': POST} processes of that side's days (-298). Each denominator gets
    its own value and change (change = all processes, change_per_proc/_post per type); a type with no process on
    a side has no value there (null). change compares the per-process values exactly in integers
    (a * n_after vs b * n_before); largest per-process difference first, then key.
    """
    def change(a, b, n_a, n_b):
        if not n_a or not n_b:
            return None
        if not a or not b:
            return 'added' if b else 'removed' if a else 'same'
        x, y = a * n_b, b * n_a
        return 'increased' if y > x else 'decreased' if y < x else 'same'
    rows = []
    for k in set(before) | set(after):
        a, b = before.get(k, 0), after.get(k, 0)
        row = dict(before=a, after=b, before_seen=len(seen[0].get(k, ())), after_seen=len(seen[1].get(k, ())))
        for name in ('process', 'proc', 'post'):
            n_a, n_b = n_before[name], n_after[name]
            row[f'before_per_{name}'] = a / n_a if n_a else None
            row[f'after_per_{name}'] = b / n_b if n_b else None
            row['change' if name == 'process' else f'change_per_{name}'] = change(a, b, n_a, n_b)
        rows.append((k, row))
    return sorted(rows, key=lambda kv: (-abs(kv[1]['after_per_process'] - kv[1]['before_per_process']),
                                        tuple('' if x is None else str(x) for x in kv[0])))


def earliest(first, key, row, job_id, processes):
    """-545: keep {key: (ts, job_id, event_id, execution_id)} of the earliest row, so a found row opens its first line
    (event ids repeat across jobs) and the process it was inside (the first by id when windows overlap)."""
    value = (ts_micros(row['ts']), job_id, row['event_id'], min(e for j, e in processes if j == job_id))
    if key not in first or value < first[key]:
        first[key] = value


def group_by_job(refs):
    """[(job_id, execution_id)] -> {job_id: {execution_id}} in first-seen job order."""
    found = {}
    for job_id, execution_id in refs:
        found.setdefault(job_id, set()).add(execution_id)
    return found



def reject(code, field, reason, status=409):
    raise ApiError(status, code, '정상 기준의 표본·범위·관측 상태를 확인하세요.',
                   details=[ErrorDetail(field=field, reason=reason)])


def required_file_incomplete(unit, job_id, config, profile, start, end):
    rows = unit.fetchall('''SELECT source_root, source_file, log_type,
        json_extract(parse_stats_json,'$.state') AS state,
        json_extract(parse_stats_json,'$.error') AS error
        FROM log_file WHERE job_id=? AND log_type IN ('sequence','submodule')
        AND (coalesce(json_extract(parse_stats_json,'$.state'),'pending')!='parsed' OR read_offset<size_bytes)''', (job_id,))
    for row in rows:
        if (row['state'] != 'failed' or row['error'] != 'FILE_TOO_LARGE'
                or profile is None or start is None or end is None):
            return True
        template = config.get('roots', {}).get(row['source_root'], {}).get('path_template')
        if not template:
            return True
        window = source_file_window(template, row['source_file'], profile, row['log_type'])
        # The catalog includes slots whose start equals End and excludes slots ending at Run.
        if window is None or (window[0] <= end and start < window[1]):
            return True
    return False


class BaselineService:
    def __init__(self, database, settings):
        self.database, self.settings = database, settings
        self.paging = CatalogPaging()
        self.guard = threading.RLock()
        self.max_scan = 5000
        self.query_seconds = 5.0
        self.max_response_bytes = 1024 * 1024

    @contextmanager
    def budget(self, unit):
        try:
            with unit.query_budget(self.query_seconds):
                yield
        except StorageError as error:
            if error.code == 'DB_QUERY_TIMEOUT':
                budget_exceeded()
            raise

    def bounded(self, model):
        if len(model.model_dump_json().encode('utf-8')) > self.max_response_bytes:
            budget_exceeded()
        return model

    def _sample(self, unit, sample, body, pm, remaining, *, profile=None, parameters=False):
        job = job_row(unit, sample.job_id)
        config = json.loads(job['config_json'])
        if (job['module_id'], job['profile_version']) != (body.module_id, body.profile_version):
            reject('BASELINE_SCOPE_MISMATCH', 'samples', 'module_id/profile_version')
        if job['status'] != 'completed' or config.get('mode') != 'full':
            reject('BASELINE_SAMPLE_INVALID', 'samples', 'completed_full_required')
        rows = unit.fetchall('''SELECT * FROM execution WHERE job_id=? AND
            (execution_id=? OR (parent_execution_id=? AND execution_type='step'))
            ORDER BY ordinal,execution_id LIMIT 1001''', (sample.job_id, sample.execution_id, sample.execution_id))
        process = next((r for r in rows if r['execution_id'] == sample.execution_id), None)
        if process is None or process['execution_type'] != 'process':
            reject('BASELINE_SAMPLE_INVALID', 'samples', 'process_required')
        if len(rows) > 1000:
            budget_exceeded()
        ids = [r['execution_id'] for r in rows]
        refs = set()
        metrics = {}
        for row in rows:
            value = metrics[row['execution_id']] = json.loads(row['metrics_json'])
            refs.update(x for x in (row['start_event_id'], row['end_event_id'],
                                    value.get('boundary_event_id'), value.get('boundary_end_event_id')) if x)
            metadata = value.get('metadata_refs', [])
            if isinstance(metadata, dict):
                metadata = [eid for v in metadata.values() for eid in v.get('event_ids', [])]
            if not isinstance(metadata, list) or any(not isinstance(eid, str) for eid in metadata):
                reject('BASELINE_SAMPLE_INVALID', 'samples', 'metadata_refs')
            refs.update(metadata)
        if len(refs) > remaining:
            budget_exceeded()
        events = unit.fetchall('''SELECT e.*,f.source_root,f.source_file,f.log_type,j.profile_version
            FROM parsed_event e JOIN log_file f ON f.job_id=e.job_id AND f.file_id=e.file_id
            JOIN analysis_job j ON j.job_id=e.job_id WHERE e.job_id=? AND
            (e.execution_id IN (SELECT value FROM json_each(?)) OR e.event_id IN (SELECT value FROM json_each(?)))
            ORDER BY e.event_id LIMIT ?''', (sample.job_id, array(ids), array(refs), remaining + 1))
        if len(events) > remaining:
            budget_exceeded()
        by_id = {r['event_id']: restore_event(r) for r in events}
        if not refs <= by_id.keys() or any(r['execution_id'] is not None and r['execution_id'] not in ids for r in events):
            reject('BASELINE_SAMPLE_INVALID', 'samples', 'foreign_or_missing_evidence')
        # Reconstruct only this process's confirmed metadata, using actual stored
        # evidence. Support both -72's map and older API fixtures' list format.
        recipe_ids = [e.event_id for e in by_id.values() if e.attrs.get('recipe') is not None]
        if any(not isinstance(by_id[eid].attrs['recipe'], str) for eid in recipe_ids):
            reject('BASELINE_SCOPE_MISMATCH', 'samples', 'invalid_recipe')
        recipe_values = {by_id[eid].attrs['recipe'] for eid in recipe_ids}
        metrics[process['execution_id']]['metadata_refs'] = {
            'recipe': {'status': 'confirmed' if len(recipe_values) == 1 else 'missing' if not recipe_values else 'conflict',
                       'event_ids': recipe_ids}}
        executions = [Execution(**{k: r[k] for k in Execution._fields if k != 'metrics'},
                                metrics=metrics[r['execution_id']]) for r in rows]
        proc = next(x for x in executions if x.execution_id == sample.execution_id)
        scope = dict(pm=config.get('pm', pm), recipe=body.recipe, process_type=body.process_type, profile_version=body.profile_version)
        mismatches = [k for k in scope_mismatch(proc, by_id, scope) if k != 'recipe']
        if recipe_values != {body.recipe}:
            mismatches.append('recipe')
        end = by_id.get(proc.end_event_id)
        if end is not None and end.process_type != body.process_type:
            mismatches.append('process_type')
        if mismatches:
            reject('BASELINE_SCOPE_MISMATCH', 'samples', ','.join(sorted(set(mismatches))))
        if sample.included:
            reasons = [r for r in sample_reasons(proc, by_id, scope) if r != 'recipe_mismatch']
            start, end = by_id.get(proc.start_event_id), by_id.get(proc.end_event_id)
            lo, hi = ts_micros(config.get('observation_start')), ts_micros(config.get('observation_end'))
            start_us = ts_micros(start.ts) if start else None
            end_us = ts_micros(end.ts) if end else None
            observed = (config.get('_lifecycle', {}).get('catalog_complete')
                        and None not in (lo, hi, start_us, end_us) and lo <= start_us <= end_us <= hi)
            if not observed:
                reasons.append('incomplete_observation')
            if any(r['parse_status'] != 'ok' for r in events):
                reasons.append('partial_evidence')
            if required_file_incomplete(unit, sample.job_id, config, profile,
                                        datetime.fromisoformat(start.ts) if observed else None,
                                        datetime.fromisoformat(end.ts) if observed else None):
                reasons.append('required_file_incomplete')
            if reasons:
                reject('BASELINE_SAMPLE_INVALID', 'samples', ','.join(sorted(set(reasons))))
            has_candidate = unit.scalar('''SELECT 1 FROM incident WHERE job_id=? AND execution_id
                IN (SELECT value FROM json_each(?)) LIMIT 1''', (sample.job_id, array(ids)))
            if (has_candidate or any(r['level'] == 'ERROR' for r in events)) and not (sample.reason and sample.reason.strip()):
                reject('BASELINE_SAMPLE_REVIEW_REQUIRED', 'samples.reason', '명시적 포함 사유가 필요합니다.', 422)
        found = None
        if parameters or any(v.kind == 'parameter' for v in getattr(body, 'items', [])):
            found, extra = self._readings(unit, sample.job_id, by_id.get(proc.start_event_id),
                                          by_id.get(proc.end_event_id), remaining - len(events))
            events = events + extra
        observations = observe(Hierarchy(executions, {}, []), by_id, found)[sample.execution_id]
        return observations, events

    def _readings(self, unit, job_id, start, end, remaining):
        """-186: param lines on the process's PM between its Run and End, grouped by their Function.

        Functions are not children of the process (D01), so only the time window ties them to it.
        """
        if start is None or end is None or ts_micros(start.ts) is None or ts_micros(end.ts) is None:
            return [], []
        rows = unit.fetchall('''SELECT e.*,f.source_root,f.source_file,f.log_type,j.profile_version
            FROM parsed_event e JOIN log_file f ON f.job_id=e.job_id AND f.file_id=e.file_id
            JOIN analysis_job j ON j.job_id=e.job_id WHERE e.job_id=? AND e.ts>=? AND e.ts<=?
            AND e.event_type='param' AND e.pm IS ? ORDER BY e.event_id LIMIT ?''',
            (job_id, start.ts[:19], end.ts[:19] + '~', start.pm, remaining + 1))
        if len(rows) > remaining:
            budget_exceeded()
        parents, ask = {}, {r['execution_id'] for r in rows} - {None}
        while ask:  # Subfunction -> Function: one more hop at most
            found = unit.fetchall('''SELECT execution_id,execution_type,parent_execution_id FROM execution
                WHERE job_id=? AND execution_id IN (SELECT value FROM json_each(?))''', (job_id, array(sorted(ask))))
            parents.update({r['execution_id']: (r['execution_type'], r['parent_execution_id']) for r in found})
            ask = {r['parent_execution_id'] for r in found if r['execution_type'] != 'function'} - {None} - parents.keys()
        events = [restore_event(r) for r in rows]
        attribution = {r['event_id']: r['execution_id'] for r in rows if r['execution_id']}
        return readings(events, attribution, parents), rows

    def calculate(self, unit, body, settings):
        module = find_module(settings, body.module_id)
        profile = load_profile(row_for(unit, body.profile_version))
        if profile.status != 'approved':
            reject('PROFILE_NOT_APPROVED', 'profile_version', 'approved_required')
        samples, raw, selected = [], {}, []
        remaining = MAX_EVENTS
        for sample in sorted(body.samples, key=lambda s: (s.job_id, s.execution_id)):
            observations, events = self._sample(unit, sample, body, module.pm, remaining, profile=profile)
            remaining -= len(events)
            raw.update({(sample.job_id, r['event_id']): r for r in events})
            if sample.included:
                selected.append((sample.job_id, sample.execution_id, observations))
            value = sample.model_dump()
            if not value['included'] and not (value['reason'] and value['reason'].strip()):
                value['reason'] = 'user_excluded'
            samples.append(value)
        requests = [ItemRequest(v.key, v.occurrence, v.kind, v.unit, v.range.model_dump()) for v in body.items]
        result = build_items(selected, requests)
        if result.errors:
            reject('BASELINE_ITEMS_INVALID', 'items', encode_json(result.errors), 422)
        items = []
        for value in result.items:
            refs = []
            for job_id, event_id in dict.fromkeys(value['sample_refs']):
                row = raw[(job_id, event_id)]
                refs.append(dict(job_id=job_id, event_id=event_id, source_root=row['source_root'],
                                 source_file=row['source_file'], line_no=int(event_id.rsplit(':', 1)[1]), ts=row['ts']))
            items.append({**value, 'sample_refs': refs})
        preview = BaselinePreview(**{k: getattr(body, k) for k in SCOPE}, items=items,
                                  samples=samples, warnings=result.warnings)
        self.bounded(preview)
        return preview, result.excluded

    def preview(self, body):
        with self.settings.guard:
            settings, _ = self.settings.get()
            with self.database.reader() as unit, self.budget(unit):
                result, _ = self.calculate(unit, body, settings)
                return result

    def discover_parameters(self, body):
        from api.baseline_parameters import discover
        with self.settings.guard:
            settings, _ = self.settings.get()
            with self.database.reader() as unit, self.budget(unit):
                return self.bounded(discover(self, unit, body, settings))

    def create(self, body):
        with self.settings.guard:
            settings, _ = self.settings.get()
            def save(unit):
                with self.budget(unit):
                    preview, exclusions = self.calculate(unit, body, settings)
                    version = unit.scalar('''SELECT coalesce(max(version),0)+1 FROM normal_baseline
                        WHERE module_id=? AND recipe=? AND process_type=?''',
                        (body.module_id, body.recipe, body.process_type))
                    baseline = Baseline(baseline_id=secrets.token_hex(16), version=version,
                        **{k: getattr(body, k) for k in SCOPE}, items=preview.items, samples=preview.samples,
                        deleted_sample_jobs=[], rules_version=settings.defaults.rules_version)
                    self.bounded(baseline)
                    metrics = dict(items=[v.model_dump(mode='json') for v in preview.items],
                        rules_version=baseline.rules_version, warnings=preview.warnings, excluded_items=exclusions)
                    stored_metrics = encode_json(metrics)
                    if len(stored_metrics.encode('utf-8')) > self.max_response_bytes:
                        budget_exceeded()
                    unit.execute('''INSERT INTO normal_baseline(baseline_id,profile_version,module_id,recipe,process_type,version,metrics_json)
                        VALUES (?,?,?,?,?,?,?)''', (baseline.baseline_id, body.profile_version, body.module_id,
                        body.recipe, body.process_type, version, stored_metrics))
                    unit.executemany('INSERT INTO baseline_execution(baseline_id,job_id,execution_id,included,reason) VALUES (?,?,?,?,?)',
                        [(baseline.baseline_id, s.job_id, s.execution_id, int(s.included), s.reason) for s in preview.samples])
                    return baseline
            return self.database.write(save)

    def delete(self, baseline_id):
        """-471: remove a baseline nobody has used yet (e.g. made by mistake) with its sample rows; the training
        analyses stay. Refused with 409 BASELINE_IN_USE while an analysis chose it (that also covers every process
        compared against it and every AI request about those) or a module default names it. Settings guard as in
        create; the execution foreign key (ON DELETE RESTRICT) is the last stop."""
        with self.settings.guard:
            settings, _ = self.settings.get()
            modules = [f'{m.equipment_id}/{m.pm}' for m in settings.modules if baseline_id in m.default_baselines]
            def remove(unit):
                if unit.scalar('SELECT 1 FROM normal_baseline WHERE baseline_id=?', (baseline_id,)) is None:
                    raise ApiError(404, 'RESOURCE_NOT_FOUND', '정상 기준을 찾을 수 없습니다.')
                jobs = unit.scalar('''SELECT count(DISTINCT j.job_id) FROM analysis_job AS j, json_each(j.config_json,'$.baselines') AS b
                    WHERE json_extract(b.value,'$.baseline_id')=?''', (baseline_id,))
                reasons = (('analysis_job', jobs and f'이 기준을 고른 분석이 {jobs}건 있습니다. 그 분석을 먼저 삭제하세요.'),
                           ('modules', modules and f'모듈 {len(modules)}개의 기본 정상 기준입니다: ' + ', '.join(modules)))
                details = [ErrorDetail(field=field, reason=reason) for field, reason in reasons if reason]
                if details:
                    raise ApiError(409, 'BASELINE_IN_USE', '사용 중인 정상 기준은 삭제할 수 없습니다.', details=details)
                unit.execute('DELETE FROM baseline_execution WHERE baseline_id=?', (baseline_id,))
                unit.execute('DELETE FROM normal_baseline WHERE baseline_id=?', (baseline_id,))
            self.database.write(remove)

    def compare(self, baseline_id, body):
        """-82: each referenced process against the stored items (-80 compare). Same scope checks as a sample.

        Cells follow the reference order, then the stored item order (parameter items: one cell per Function run).
        -545: new_alarms/new_events are alarms and WARN/ERROR line templates inside the referenced processes that never
        appear inside the baseline's included sample processes (the -307 patch counting rule, nothing stored anew).
        """
        refs = [(e.job_id, e.execution_id) for e in body.executions]
        if len(set(refs)) != len(refs):
            reject('VALIDATION_ERROR', 'executions', 'duplicate_execution', 422)
        with self.settings.guard:
            settings, _ = self.settings.get()
            with self.database.reader() as unit, self.budget(unit):
                row = unit.fetchone('SELECT *,length(CAST(metrics_json AS BLOB)) AS size FROM normal_baseline WHERE baseline_id=?', (baseline_id,))
                if row is None:
                    raise ApiError(404, 'RESOURCE_NOT_FOUND', '정상 기준을 찾을 수 없습니다.')
                if row['size'] > self.max_response_bytes:
                    budget_exceeded()
                metrics = json.loads(row['metrics_json'])
                scope = SimpleNamespace(**{k: row[k] for k in SCOPE}, items=[SimpleNamespace(kind=i['kind']) for i in metrics['items']])
                pm = find_module(settings, row['module_id']).pm
                cells, remaining = [], MAX_EVENTS
                for job_id, execution_id in refs:
                    observations, events = self._sample(unit, TrainingSample(job_id=job_id, execution_id=execution_id,
                                                                              included=False, reason='compare'), scope, pm, remaining)
                    remaining -= len(events)
                    for r in compare(observations, metrics['items'], deviation_percent=settings.defaults.deviation_percent):
                        cells.append(dict(execution=dict(job_id=job_id, execution_id=execution_id), key=r['key'],
                                          occurrence=r['occurrence'], value=r['value'], sigma=r['sigma'],
                                          reason=r['reason'] or r['sigma_reason'], event_ids=r['event_ids'][:8]))
                warnings = list(metrics.get('warnings', []))
                normal = [(s['job_id'], s['execution_id']) for s in unit.fetchall(
                    'SELECT job_id,execution_id FROM baseline_execution WHERE baseline_id=? AND included=1', (baseline_id,))]
                deleted = deleted_sample_jobs(unit, baseline_id)
                if deleted:
                    warnings.append(f'samples_deleted:{len(deleted)}')
                new_alarms, new_events = [], []
                if normal:  # every sample analysis deleted: nothing to call new against
                    sides = [self._inside_counts(unit, side) for side in (normal, refs)]
                    for name, (_, _, _, unobserved) in zip(('baseline', 'compared'), sides):
                        if unobserved:
                            warnings.append(f'alarm_unobserved:{name}')
                    (counts, _, _, _), (found, seen, first, _) = sides
                    for i, name, fields, out in ((1, 'new_alarms', ('pm', 'alarm_id'), new_alarms),
                                                 (2, 'new_events', ('pm', 'submodule', 'level', 'template'), new_events)):
                        rows = sorted(((k, n) for k, n in found[i].items() if k not in counts[i]),
                                      key=lambda kn: (-kn[1], tuple('' if x is None else str(x) for x in kn[0])))
                        if len(rows) > MAX_PATCH_ROWS:
                            warnings.append(f'{name}_truncated:{len(rows)}')
                        out.extend(dict(zip(fields, k), count=n, processes=len(seen[i][k]), job_id=first[i][k][1], event_id=first[i][k][2],
                                        execution_id=first[i][k][3])
                                   for k, n in rows[:MAX_PATCH_ROWS])
                    # an alarm row also carries its earliest ACT's Severity and message, as written (500 rows at most)
                    acts = {}
                    for job_id, ids in group_by_job((r['job_id'], r['event_id']) for r in new_alarms).items():
                        for a in unit.fetchall('''SELECT event_id,json_extract(attrs_json,'$.severity') AS severity,
                            json_extract(attrs_json,'$.alarm_message') AS message FROM parsed_event
                            WHERE job_id=? AND event_id IN (SELECT value FROM json_each(?))''', (job_id, array(sorted(ids)))):
                            acts[job_id, a['event_id']] = a
                    for r in new_alarms:
                        a = acts.get((r['job_id'], r['event_id']))
                        r['severity'] = None if a is None or a['severity'] is None else str(a['severity'])
                        r['message'] = (str(a['message']).strip() or None) if a is not None and a['message'] is not None else None
                else:
                    warnings.append('samples_unavailable')
                return self.bounded(BaselineComparison(baseline_id=baseline_id, cells=cells, baseline_processes=len(normal),
                                                       new_alarms=new_alarms, new_events=new_events, warnings=warnings))

    def _inside_counts(self, unit, refs):
        """-545: processes [(job_id, execution_id)] -> (counts, seen, first, alarm_unobserved) by the -307 patch rule.

        counts/seen/first are ([0] incidents, [1] alarms, [2] WARN/ERROR lines); first[i][key] = (ts, job_id, event_id, execution_id) of
        the earliest trigger or line inside the processes, so a row opens its own source.
        """
        counts, seen, first, unobserved = ({}, {}, {}), ({}, {}, {}), ({}, {}, {}), False
        for job_id, ids in group_by_job(refs).items():
            inside = self._patch_windows(unit, job_id, ids, dict(process=0, proc=0, post=0))
            self._patch_counts(unit, job_id, inside, counts, seen, first)
            self._patch_lines(unit, job_id, inside, counts[2], seen[2], first[2])
            unobserved = unobserved or self._alarm_unobserved(unit, job_row(unit, job_id))
        return counts, seen, first, unobserved

    @staticmethod
    def _alarm_unobserved(unit, job):
        """-298: the executor's alarm coverage rule (ALARM_UNAVAILABLE or not fully parsed alarm files)."""
        return (any(i['code'] == 'ALARM_UNAVAILABLE' for i in diagnostics(job).get('issues', []))
                or not alarm_files_observed(unit, job['job_id']))

    def compare_modules(self, body):
        """-83/-279: 2~6 groups of picked processes (may span jobs), Step means side by side.

        Only paired SUCCESS processes with one confirmed recipe enter a mean; every group's used processes must
        share one recipe/process type and all jobs one profile. Picking a day's whole recipe gives the -83 result.
        """
        picked = [[(e.job_id, e.execution_id) for e in g.executions] for g in body.groups]
        flat = [ref for refs in picked for ref in refs]
        if len(set(flat)) != len(flat):
            reject('VALIDATION_ERROR', 'groups', 'duplicate_execution', 422)
        with self.settings.guard:
            settings, _ = self.settings.get()
            with self.database.reader() as unit, self.budget(unit):
                runs, profiles, remaining = {}, set(), MAX_EVENTS  # one budget across all groups
                for job_id, execution_ids in group_by_job(flat).items():  # one execution and one event query per job
                    job = job_row(unit, job_id)
                    if job['status'] != 'completed' or json.loads(job['config_json']).get('mode') != 'full':
                        reject('BASELINE_SAMPLE_INVALID', 'groups', 'completed_full_required')
                    find_module(settings, job['module_id'])  # the PM must still be registered
                    profiles.add(job['profile_version'])
                    found, used = self._job_runs(unit, job_id, remaining, execution_ids)
                    remaining -= used
                    runs.update(((job_id, execution_id), run) for execution_id, run in found.items())
                if len(profiles) != 1:
                    reject('BASELINE_SCOPE_MISMATCH', 'groups', 'profile_version')
        used = [[runs[ref] for ref in refs if ref in runs] for refs in picked]
        if not all(used):
            reject('BASELINE_SAMPLE_INVALID', 'groups', 'no_completed_process')
        scopes = {scope for group in used for scope, _ in group}
        if len(scopes) != 1:
            reject('BASELINE_SCOPE_MISMATCH', 'groups', 'recipe/process_type')
        (recipe, process_type), = scopes
        cells, top = module_comparison([[run for _, run in group] for group in used], body.reference)
        return self.bounded(ModuleComparison(
            recipe=recipe, process_type=process_type, reference=body.reference, cells=cells, top_items=top,
            groups=[dict(selected_count=len(refs), used_count=len(group)) for refs, group in zip(picked, used)]))

    def _job_runs(self, unit, job_id, remaining, execution_ids=None, field='groups'):
        """Paired SUCCESS processes of a job: ({execution_id: ((recipe, process_type), observe result)}, events read).

        execution_ids limits the read to those processes and their Steps; each must be a process of the job.
        Batched per job (executions, then one event query) so a day with hundreds of processes stays a few queries.
        """
        if execution_ids is None:
            rows = unit.fetchall('''SELECT * FROM execution WHERE job_id=? AND execution_type IN ('process','step')
                ORDER BY ordinal,execution_id''', (job_id,))
        else:
            ids = array(sorted(execution_ids))
            rows = unit.fetchall('''SELECT * FROM execution WHERE job_id=? AND execution_type IN ('process','step')
                AND (execution_id IN (SELECT value FROM json_each(?)) OR parent_execution_id IN (SELECT value FROM json_each(?)))
                ORDER BY ordinal,execution_id''', (job_id, ids, ids))
            if {r['execution_id'] for r in rows if r['execution_type'] == 'process'} != set(execution_ids):
                reject('BASELINE_SAMPLE_INVALID', field, 'process_required')
        metrics = {r['execution_id']: json.loads(r['metrics_json']) for r in rows}
        refs = set()
        for r in rows:
            value = metrics[r['execution_id']]
            refs.update(x for x in (r['start_event_id'], r['end_event_id'], value.get('boundary_event_id'),
                                    value.get('boundary_end_event_id')) if x)
            metadata = value.get('metadata_refs', [])
            refs.update(metadata if isinstance(metadata, list) else [e for v in metadata.values() for e in v.get('event_ids', [])])
        if len(refs) > remaining:
            budget_exceeded()
        events = unit.fetchall('''SELECT e.*,f.source_root,f.source_file,f.log_type,j.profile_version
            FROM parsed_event e JOIN log_file f ON f.job_id=e.job_id AND f.file_id=e.file_id
            JOIN analysis_job j ON j.job_id=e.job_id WHERE e.job_id=? AND e.event_id IN (SELECT value FROM json_each(?))''',
            (job_id, array(sorted(refs))))
        by_id = {r['event_id']: restore_event(r) for r in events}
        steps = {}
        for r in rows:
            if r['execution_type'] == 'step':
                steps.setdefault(r['parent_execution_id'], []).append(r)
        runs = {}
        for r in rows:
            start, end = by_id.get(r['start_event_id']), by_id.get(r['end_event_id'])
            if (r['execution_type'] != 'process' or r['pairing_status'] != 'paired' or start is None or end is None
                    or end.status != 'SUCCESS' or start.process_type is None):
                continue
            metadata = metrics[r['execution_id']].get('metadata_refs', [])
            ids = metadata if isinstance(metadata, list) else [e for v in metadata.values() for e in v.get('event_ids', [])]
            ids = ids or [r['start_event_id'], r['end_event_id']]  # no stored refs: the process's own lines, like _sample
            recipes = {by_id[e].attrs['recipe'] for e in ids if e in by_id and by_id[e].attrs.get('recipe') is not None}
            if len(recipes) != 1:
                continue
            members = [r, *steps.get(r['execution_id'], [])]
            executions = [Execution(**{k: m[k] for k in Execution._fields if k != 'metrics'}, metrics=metrics[m['execution_id']])
                          for m in members]
            runs[r['execution_id']] = ((next(iter(recipes)), start.process_type),
                                       observe(Hierarchy(executions, {}, []), by_id)[r['execution_id']])
        return runs, len(events)

    def compare_patches(self, body):
        """-187/-280: processes picked before and after a patch (any completed jobs of one module).

        Steps: -83 comparison of the picked processes, before as reference. -307: everything else counts only inside
        the picked processes (time within Run~End, both ends included); a line, alarm or candidate between processes
        or without a time is not compared. incidents (-181 grouping key, by repeat_count), alarms (episodes by pm,
        alarm id; ACT time) and events (WARN/ERROR lines by pm, submodule, level, template; alarm lines excluded).
        Per-process values divide by the picked processes; *_seen is how many picked processes had the key, so a
        pattern that appears or goes away is told apart from one that only repeats more. Time is only compared; a
        line is not linked to the process (D01). A day on both sides would cancel out and is refused.
        """
        sides = [[(e.job_id, e.execution_id) for e in side.executions] for side in (body.before, body.after)]
        if len(set(sides[0] + sides[1])) != len(sides[0]) + len(sides[1]):
            reject('VALIDATION_ERROR', 'executions', 'duplicate_execution', 422)
        days = [group_by_job(refs) for refs in sides]
        if days[0].keys() & days[1].keys():
            reject('VALIDATION_ERROR', 'executions', 'same_job_on_both_sides', 422)
        warnings = []
        with self.settings.guard:
            settings, _ = self.settings.get()
            with self.database.reader() as unit, self.budget(unit):
                jobs = {}
                for job_id in [*days[0], *days[1]]:
                    job = jobs[job_id] = job_row(unit, job_id)
                    if job['status'] != 'completed' or json.loads(job['config_json']).get('mode') != 'full':
                        reject('BASELINE_SAMPLE_INVALID', 'executions', 'completed_full_required')
                if len({job['module_id'] for job in jobs.values()}) != 1:
                    reject('BASELINE_SCOPE_MISMATCH', 'executions', 'module_id')
                find_module(settings, next(iter(jobs.values()))['module_id'])  # the PM must still be registered
                if len({job['profile_version'] for job in jobs.values()}) != 1:
                    warnings.append('profile_changed')
                found = []
                for name, side in zip(('before', 'after'), days):
                    counts, seen, runs = ({}, {}, {}), ({}, {}, {}), {}  # incidents, alarms, lines
                    processes, picked = dict(process=0, proc=0, post=0), dict(process=0, proc=0, post=0)
                    for job_id, ids in side.items():  # a whole day each: 10,000 events per job
                        for scope, run in self._job_runs(unit, job_id, MAX_EVENTS, ids, 'executions')[0].values():
                            runs.setdefault(scope, []).append(run)
                        inside = self._patch_windows(unit, job_id, ids, picked)
                        self._patch_counts(unit, job_id, inside, counts, seen)
                        self._patch_lines(unit, job_id, inside, counts[2], seen[2])
                        for r in unit.fetchall('''SELECT coalesce(s.process_type,e.process_type) AS t,count(*) AS n FROM execution x
                            LEFT JOIN parsed_event s ON s.job_id=x.job_id AND s.event_id=x.start_event_id
                            LEFT JOIN parsed_event e ON e.job_id=x.job_id AND e.event_id=x.end_event_id
                            WHERE x.job_id=? AND x.execution_type='process' GROUP BY t''', (job_id,)):
                            processes['process'] += r['n']
                            if r['t'] in ('PROC', 'POST'):
                                processes[r['t'].lower()] += r['n']
                        if self._alarm_unobserved(unit, jobs[job_id]):
                            warnings.append(f'alarm_unobserved:{name}')
                    found.append((counts, seen, runs, processes, picked))
        warnings = list(dict.fromkeys(warnings))
        incidents, alarms, events = (patch_rows(found[0][0][i], found[1][0][i], found[0][4], found[1][4],
                                                (found[0][1][i], found[1][1][i])) for i in range(3))
        runs = [found[0][2], found[1][2]]
        steps = []
        for recipe, process_type in sorted(set(runs[0]) | set(runs[1])):
            cells, _ = module_comparison([runs[0].get((recipe, process_type), []), runs[1].get((recipe, process_type), [])], 'first')
            pairs = {}
            for cell in cells:
                pairs.setdefault((cell['key'], cell['occurrence']), {})[cell['group_index']] = cell
            for (key, occurrence), pair in pairs.items():
                before, after = pair[0], pair[1]
                reason = ('not_in_before' if before['mean_ms'] is None else 'not_in_after' if after['mean_ms'] is None
                          else after['reason'])
                steps.append(dict(recipe=recipe, process_type=process_type, key=key, occurrence=occurrence,
                                  before_count=before['sample_count'], after_count=after['sample_count'],
                                  before_ms=before['mean_ms'], after_ms=after['mean_ms'],
                                  delta_ms=after['delta_ms'], delta_percent=after['delta_percent'],
                                  band=after['band'], reason=reason))
        for name, rows in (('incidents', incidents), ('alarms', alarms), ('events', events)):
            if len(rows) > MAX_PATCH_ROWS:
                warnings.append(f'{name}_truncated:{len(rows)}')
        return self.bounded(PatchComparison(
            before_processes=len(sides[0]), after_processes=len(sides[1]), before_jobs=len(days[0]),
            after_jobs=len(days[1]), before_day_processes=found[0][3]['process'],
            after_day_processes=found[1][3]['process'], before_day_procs=found[0][3]['proc'],
            after_day_procs=found[1][3]['proc'], before_day_posts=found[0][3]['post'], after_day_posts=found[1][3]['post'], warnings=warnings, steps=steps,
            incidents=[dict(zip(('rule_id', 'candidate_type', 'pm', 'submodule', 'function', 'template'), k), **v)
                       for k, v in incidents[:MAX_PATCH_ROWS]],
            alarms=[dict(zip(('pm', 'alarm_id'), k), **v) for k, v in alarms[:MAX_PATCH_ROWS]],
            events=[dict(zip(('pm', 'submodule', 'level', 'template'), k), **v) for k, v in events[:MAX_PATCH_ROWS]]))

    def _patch_windows(self, unit, job_id, ids, picked):
        """Picked processes of one job -> inside(ts): the picked processes whose Run~End holds ts. Adds to picked counts.

        A picked process without both times has no window. Windows of different processes may overlap (PROC and POST).
        """
        spans = []
        for r in unit.fetchall('''SELECT x.execution_id,s.ts AS start,e.ts AS end,coalesce(s.process_type,e.process_type) AS t
            FROM execution x LEFT JOIN parsed_event s ON s.job_id=x.job_id AND s.event_id=x.start_event_id
            LEFT JOIN parsed_event e ON e.job_id=x.job_id AND e.event_id=x.end_event_id
            WHERE x.job_id=? AND x.execution_id IN (SELECT value FROM json_each(?))''', (job_id, array(sorted(ids)))):
            picked['process'] += 1
            if r['t'] in ('PROC', 'POST'):
                picked[r['t'].lower()] += 1
            start, end = ts_micros(r['start']), ts_micros(r['end'])
            if start is not None and end is not None:
                spans.append((start, end, (job_id, r['execution_id'])))
        spans.sort()
        starts, reach = [s for s, _, _ in spans], list(accumulate((e for _, e, _ in spans), max))

        def inside(ts):
            t, found = ts_micros(ts), []
            if t is not None:
                i = bisect_right(starts, t) - 1
                while i >= 0 and reach[i] >= t:  # reach: the latest end so far, so an earlier window can still hold t
                    if spans[i][1] >= t:
                        found.append(spans[i][2])
                    i -= 1
            return found
        return inside

    def _patch_lines(self, unit, job_id, inside, counts, seen, first=None):
        """WARN/ERROR lines of one job inside the picked processes (alarm lines excluded, they are in alarms), added to
        counts {(pm, submodule, level, template): n} and seen {key: picked processes}. The next day's process files the
        job also stores are outside the picked windows, so the -298 observation_end cut is not needed any more.
        first (-545), when given, keeps {key: (ts, job_id, event_id, execution_id)} of the earliest line.
        """
        templates = {}
        for r in unit.fetchall('''SELECT event_id,pm,submodule,level,message,json_extract(attrs_json,'$.error') AS error,ts
            FROM parsed_event WHERE job_id=? AND level IN ('WARN','ERROR') AND event_type NOT LIKE 'alarm%' AND ts IS NOT NULL''',
                               (job_id,)):
            processes = inside(r['ts'])
            if processes:
                text = r['error'] or r['message']
                if text not in templates:
                    templates[text] = _template_of(text)
                key = (r['pm'], r['submodule'], r['level'], templates[text])
                counts[key] = counts.get(key, 0) + 1
                seen.setdefault(key, set()).update(processes)
                if first is not None:
                    earliest(first, key, r, job_id, processes)

    def _patch_counts(self, unit, job_id, inside, counts, seen, first=None):
        """Stored candidates of one job whose trigger time is inside the picked processes, added to counts/seen:
        [0] incidents {-181 key: repeat_count}, [1] alarms {(pm, alarm_id): episodes} (the trigger is the ACT).
        first (-545), when given, keeps first[i][key] = (ts, job_id, event_id, execution_id) of the earliest trigger."""
        rows = unit.fetchall('''SELECT i.candidate_type,i.metrics_json,e.event_id,e.ts,e.pm,e.submodule,e.function,e.message,e.attrs_json
            FROM incident i JOIN incident_evidence v ON v.job_id=i.job_id AND v.incident_id=i.incident_id AND v.role='trigger'
            JOIN parsed_event e ON e.job_id=v.job_id AND e.event_id=v.event_id WHERE i.job_id=?''', (job_id,))
        for r in rows:
            processes = inside(r['ts'])
            if not processes:
                continue
            metrics, attrs = json.loads(r['metrics_json']), json.loads(r['attrs_json'] or '{}')
            count = metrics.get('selection', {}).get('repeat_count', 1)  # jobs before -181 count one per row
            rule = metrics.get('rule_id')
            if rule == 'alarm':
                i, key = 1, (r['pm'], str(attrs.get('alarm_id') or '').lstrip('0') or None)
            else:
                template = _template_of(attrs.get('error') or r['message']) if rule == 'error' else None
                i, key = 0, (rule, r['candidate_type'], r['pm'], r['submodule'], r['function'], template)
            counts[i][key] = counts[i].get(key, 0) + count
            seen[i].setdefault(key, set()).update(processes)
            if first is not None:
                earliest(first[i], key, r, job_id, processes)

    def detail(self, baseline_id):
        with self.database.reader() as unit, self.budget(unit):
            row = unit.fetchone('SELECT *,length(CAST(metrics_json AS BLOB)) AS size FROM normal_baseline WHERE baseline_id=?', (baseline_id,))
            if row is None:
                raise ApiError(404, 'RESOURCE_NOT_FOUND', '정상 기준을 찾을 수 없습니다.')
            if row['size'] > self.max_response_bytes:
                budget_exceeded()
            metrics = json.loads(row['metrics_json'])
            samples = unit.fetchall('SELECT job_id,execution_id,included,reason FROM baseline_execution WHERE baseline_id=? ORDER BY job_id,execution_id LIMIT 201', (baseline_id,))
            if len(samples) > 200:
                budget_exceeded()
            deleted = deleted_sample_jobs(unit, baseline_id)
            return self.bounded(Baseline(baseline_id=baseline_id, version=row['version'],
                **{k: row[k] for k in SCOPE}, items=without_deleted(metrics['items'], deleted),
                samples=[{**s, 'included': bool(s['included'])} for s in samples], deleted_sample_jobs=deleted,
                rules_version=metrics['rules_version']))

    def list(self, filters, limit, cursor):
        with self.guard:
            binding = digest(dict(path='baselines', filters=filters, limit=limit))
            snapshot, offset = None, 0
            if cursor:
                sid, offset, snapshot = self.paging.resolve(cursor, binding, limit)
            clauses, params = [], []
            for key in SCOPE:
                if filters[key] is not None:
                    clauses.append('b.' + key + '=?'); params.append(filters[key])
            where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
            with self.database.reader() as unit, self.budget(unit):
                rows = unit.fetchall('''SELECT b.baseline_id,b.version,b.profile_version,b.module_id,b.recipe,b.process_type,
                    coalesce(json_array_length(b.metrics_json,'$.items'),0) AS item_count,
                    (SELECT count(*) FROM baseline_execution s WHERE s.baseline_id=b.baseline_id AND s.included=1) AS included_samples,
                    (SELECT count(DISTINCT ref.value) FROM json_tree(b.metrics_json) AS ref WHERE ''' + DELETED_REF + ''') AS deleted_sample_jobs
                    FROM normal_baseline b''' + where + ' ORDER BY b.module_id,b.recipe,b.process_type,b.version DESC,b.baseline_id LIMIT ?',
                    (*params, self.max_scan + 1))
            if len(rows) > self.max_scan:
                budget_exceeded()
            signature = digest(rows)
            if snapshot is not None and snapshot.signature != signature:
                stale()
            if not rows:
                return BaselineSummaryPage(items=[], page=dict(next_cursor=None, previous_cursor=None, provisional=False))
            if snapshot is None:
                sid = self.paging.create(binding, '', signature, rows)
            items, page = self.paging.page(sid, offset, limit)
            return self.bounded(BaselineSummaryPage(items=items, page=page))

    def close(self):
        self.paging.close()
