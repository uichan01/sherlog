"""Read-only incident snapshots with session-bound cursors and explicit limits."""
import json

from pydantic import ValidationError

from analysis.ordering import ts_micros
from api.catalog_paging import digest, invalid_cursor, stale
from api.errors import ApiError
from api.event_models import EventRecord
from api.event_repository import restore_event
from api.execution_models import Job, JobConfig
from api.execution_repository import budget_exceeded
from api.execution_service import ExecutionService
from api.incident_models import Incident, IncidentDetail, IncidentSummary, IncidentSummaryPage
from api.incident_distribution import classification_counts, histogram, search_text
from api.incident_repository import REQUEST_ORDER, invalid_incident, summaries
from api.job_repository import ACTIVE, diagnostics, job_row


class IncidentService:
    def __init__(self, database):
        self.budget = ExecutionService(database)
        self.max_candidates = 5000
        self.max_evidence = 1000

    def close(self):
        self.budget.close()

    def _summaries(self, unit, job_id, incident_id=None):
        rows = summaries(unit, job_id, self.max_candidates, incident_id)
        if len(rows) > self.max_candidates:
            budget_exceeded()
        result = []
        for row in rows:
            if not row.pop('evidence_count'):
                invalid_incident()
            message = row.pop('message')
            row['title'] = row['candidate_type'] + (': ' + message if message else '')
            try:
                if any(v is not None and ts_micros(v) is None for v in (row['start_ts'], row['end_ts'])):
                    invalid_incident()
                result.append(IncidentSummary.model_validate(row))
            except ValidationError:
                invalid_incident()
        # Earliest evidence first, undated last, deterministic ID tie break.
        result.sort(key=lambda r: (r.start_ts is None, ts_micros(r.start_ts) or 0, r.incident_id))
        return result

    def list(self, job_id, filters, limit, cursor):
        with self.budget.snapshot() as unit:
            saved = job_row(unit, job_id)
            execution_id = filters.get('execution_id')
            related_ids = None
            if execution_id is not None:
                selected = unit.fetchone('SELECT execution_type FROM execution WHERE job_id=? AND execution_id=?', (job_id, execution_id))
                if selected is None:
                    raise ApiError(404, 'RESOURCE_NOT_FOUND', '실행을 찾을 수 없습니다.')
                if selected['execution_type'] == 'process':
                    # -563: CROSS JOIN pins the order (as -511 timeline and execution_service): a plain join let SQLite
                    # rescan the whole job's executions for every descendant, past the 2 s budget on a real process.
                    related_ids = {row['execution_id'] for row in unit.fetchall('''WITH RECURSIVE related(execution_id) AS (
                        SELECT execution_id FROM execution WHERE job_id=? AND execution_id=?
                        UNION SELECT e.execution_id FROM related r CROSS JOIN execution e
                        WHERE e.job_id=? AND e.parent_execution_id=r.execution_id
                    ) SELECT execution_id FROM related''', (job_id, execution_id, job_id))}
            candidates = self._summaries(unit, job_id)
            config = json.loads(saved['config_json'])
            job = Job(**{k: saved[k] for k in ('job_id', 'profile_version', 'module_id', 'target_date', 'status', 'stage', 'progress', 'created_at', 'started_at', 'finished_at')},
                      config=JobConfig(**{k: config[k] for k in JobConfig.model_fields}), issues=diagnostics(saved).get('issues', []))
            coverage, _ = self.budget._coverage(unit, job, config)
            binding = digest(dict(path='incidents', job=job_id, filters=filters, limit=limit))
            signature = digest([saved, coverage, [r.model_dump() for r in candidates]])
            anchor, direction = self.budget._resolve(cursor, binding, signature) if cursor else (None, 'after')
            provisional = saved['status'] in ACTIVE
            if cursor and provisional:
                stale()
            needle = (filters.get('search') or '').strip().casefold()
            items = [r for r in candidates if (related_ids is None or r.execution_id in related_ids)
                     and (execution_id is None or related_ids is not None or r.execution_id == execution_id)
                     and (filters.get('candidate_type') is None or r.candidate_type == filters['candidate_type'])
                     and (not needle or needle in search_text(r))]
            counts = classification_counts(items)
            classification = filters.get('classification')
            if classification is not None:
                items = [r for r in items if (r.classification or 'unclassified') == classification]
            # The graph retains the full filtered distribution when a bar selects a time range.
            distribution = histogram(items)
            if filters.get('start') is not None:
                lower, upper = ts_micros(filters['start']), ts_micros(filters['end'])
                items = [r for r in items if r.start_ts is not None and lower <= ts_micros(r.start_ts) < upper]
            total_count = len(items)
            start, end = 0, min(limit, len(items))
            if anchor:
                index = anchor[0] - 1
                if index >= len(items) or items[index].incident_id != anchor[1]:
                    invalid_cursor()
                if direction == 'after':
                    start, end = index + 1, min(index + 1 + limit, len(items))
                else:
                    start, end = max(0, index - limit), index
            previous = following = None
            if not provisional and start < end:
                if start:
                    previous = self.budget._cursor(binding, signature, [start + 1, items[start].incident_id], 'before')
                if end < len(items):
                    following = self.budget._cursor(binding, signature, [end, items[end - 1].incident_id], 'after')
            result = IncidentSummaryPage(items=items[start:end], coverage=coverage, total_count=total_count,
                histogram=distribution, classification_counts=counts,
                page=dict(previous_cursor=previous, next_cursor=following, provisional=provisional))
            self.budget.bounded(result)
            return result

    def detail(self, job_id, incident_id):
        with self.budget.snapshot() as unit:
            return self.detail_unit(unit, job_id, incident_id)

    def detail_unit(self, unit, job_id, incident_id):
        job_row(unit, job_id)
        row = unit.fetchone('SELECT execution_id,length(metrics_json)+length(feedback_json) AS size FROM incident WHERE job_id=? AND incident_id=?', (job_id, incident_id))
        if row is None:
            raise ApiError(404, 'RESOURCE_NOT_FOUND', '사건을 찾을 수 없습니다.')
        if row['size'] > self.budget.max_response_bytes:
            budget_exceeded()
        # Same projection/selection rules as the list, scoped to this job.
        summary = next((r for r in self._summaries(unit, job_id, incident_id) if r.incident_id == incident_id), None)
        evidence_size = unit.scalar('''SELECT coalesce(sum(length(e.message)+length(e.args_json)+length(e.params_json)+length(e.attrs_json)),0)
            FROM incident_evidence v JOIN parsed_event e ON e.job_id=v.job_id AND e.event_id=v.event_id
            WHERE v.job_id=? AND v.incident_id=?''', (job_id, incident_id))
        if evidence_size > self.budget.max_response_bytes:
            budget_exceeded()
        evidence = unit.fetchall('''SELECT e.*,f.source_root,f.source_file,f.log_type,j.profile_version,v.role
            FROM incident_evidence v JOIN parsed_event e ON e.job_id=v.job_id AND e.event_id=v.event_id
            JOIN log_file f ON f.job_id=e.job_id AND f.file_id=e.file_id
            JOIN analysis_job j ON j.job_id=e.job_id
            WHERE v.job_id=? AND v.incident_id=? ORDER BY e.event_id,v.role LIMIT ?''',
            (job_id, incident_id, self.max_evidence + 1))
        if len(evidence) > self.max_evidence:
            budget_exceeded()
        if not evidence or summary is None:
            invalid_incident()
        stored = unit.fetchone('SELECT metrics_json,feedback_json FROM incident WHERE job_id=? AND incident_id=?', (job_id, incident_id))
        latest = unit.scalar('SELECT a.analysis_id FROM ai_analysis a WHERE a.job_id=? AND a.incident_id=? ORDER BY ' + REQUEST_ORDER + ' LIMIT 1', (job_id, incident_id))
        try:
            result = IncidentDetail(incident=Incident(**summary.model_dump(), metrics=json.loads(stored['metrics_json']), feedback=json.loads(stored['feedback_json'])),
                evidence=[dict(role=r['role'], record=EventRecord(job_id=job_id, file_id=r['file_id'], execution_id=r['execution_id'], event=restore_event(r))) for r in evidence],
                latest_analysis_id=latest)
        except (ValidationError, ValueError, TypeError, KeyError):
            invalid_incident()
        self.budget.bounded(result)
        return result
