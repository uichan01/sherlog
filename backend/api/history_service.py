"""Metadata-only history and writer-serialized, reference-preserving retention."""
import asyncio
import threading

from api.catalog_paging import CatalogPaging, digest, stale
from api.catalog_service import date_value
from api.errors import ApiError
from api.execution_repository import budget_exceeded
from api.job_models import JobListPage
from api.job_repository import ACTIVE, CREATED_KEY, job_row
from api.models import ErrorDetail
from api.settings_service import invalid
from storage import StorageError, encode_json


def in_use(reason, extra=()):
    raise ApiError(409, 'RESOURCE_IN_USE', '다른 결과나 요청에서 참조하는 작업은 삭제할 수 없습니다.',
                   details=[ErrorDetail(field='job_id', reason=reason), *extra])


class HistoryService:
    def __init__(self, database, settings, *, invalidate=None, ai_busy=None, job_busy=None):
        self.database, self.settings = database, settings
        self.invalidate = invalidate or (lambda job_id: None)
        self.ai_busy = ai_busy or (lambda job_id: False)
        self.job_busy = job_busy or (lambda job_id: False)
        self.paging = CatalogPaging()
        self.guard = threading.RLock()
        self.max_scan = 5000
        self.query_seconds = 2.0
        self.wake = asyncio.Event()
        self.closed = False
        self.task = self.loop = None
        self.last_error = None

    def start(self):
        self.loop = asyncio.get_running_loop()
        self.task = self.loop.create_task(self._maintain())

    def notify(self):
        if self.loop is not None and not self.closed:
            self.loop.call_soon_threadsafe(self.wake.set)

    async def _maintain(self):
        while not self.closed:
            self.wake.clear()
            try:
                await asyncio.to_thread(self.prune)
                self.last_error = None
            except (ApiError, StorageError) as error:
                # Retention must not turn a committed analysis/settings save into
                # a failed request. Retry at the next boundary or in one minute.
                self.last_error = error.code
            if not self.closed:
                try:
                    await asyncio.wait_for(self.wake.wait(), timeout=60)
                except TimeoutError:
                    pass

    def list(self, filters, limit, cursor):
        for name in ('date_from', 'date_to'):
            if filters[name] is not None:
                date_value(filters[name])
        if filters['date_from'] and filters['date_to'] and filters['date_from'] > filters['date_to']:
            invalid('date_to')
        with self.guard:
            binding = digest(dict(path='jobs', filters=filters, limit=limit))
            snapshot = None
            offset = 0
            if cursor:
                sid, offset, snapshot = self.paging.resolve(cursor, binding, limit)
            clauses, args = ["json_extract(config_json,'$.mode')=?"], [filters['mode']]
            for name, column, operator in (('module_id', 'module_id', '='), ('status', 'status', '='),
                                            ('date_from', 'target_date', '>='), ('date_to', 'target_date', '<=')):
                if filters[name] is not None:
                    clauses.append(column + operator + '?')
                    args.append(filters[name])
            try:
                with self.database.reader() as unit, unit.query_budget(self.query_seconds):
                    rows = unit.fetchall("SELECT job_id,profile_version,module_id,json_extract(config_json,'$.equipment_id') AS equipment_id,json_extract(config_json,'$.pm') AS pm,target_date,status,stage,progress,created_at,started_at,finished_at,"
                        "json_extract(config_json,'$.mode') AS mode FROM analysis_job WHERE " + ' AND '.join(clauses) +
                        f' ORDER BY {CREATED_KEY} DESC,job_id DESC LIMIT ?', (*args, self.max_scan + 1))
                    if len(rows) > self.max_scan:
                        budget_exceeded()
            except StorageError as error:
                if error.code == 'DB_QUERY_TIMEOUT':
                    budget_exceeded()
                raise
            signature = digest(rows)
            if snapshot is not None:
                if snapshot.signature != signature:
                    stale()
            else:
                sid = self.paging.create(binding, 'jobs', signature, rows)
            values, page = self.paging.page(sid, offset, limit)
            page['provisional'] = any(row['status'] in ACTIVE for row in rows)
            return JobListPage(items=values, page=page)

    def _check(self, unit, job_id, detach_baselines=False):
        try:
            with unit.query_budget(self.query_seconds):
                self._references(unit, job_id, detach_baselines)
        except StorageError as error:
            if error.code == 'DB_QUERY_TIMEOUT':
                budget_exceeded()
            raise

    def _references(self, unit, job_id, detach_baselines=False):
        row = job_row(unit, job_id)
        if row['status'] in ACTIVE:
            raise ApiError(409, 'JOB_ACTIVE', '진행 중 작업은 먼저 취소하고 종료를 확인하세요.')
        if self.job_busy(job_id):
            in_use('job_executor')
        if self.ai_busy(job_id) or unit.scalar("SELECT 1 FROM ai_analysis WHERE job_id=? AND status IN ('queued','running') LIMIT 1", (job_id,)):
            in_use('active_ai')
        if unit.scalar('SELECT sherlog_job_leased(?)', (job_id,)):
            in_use('export_lease')
        # JSON citations have no FK. Preserve old AI input snapshots, including
        # references outside the owning job.
        sources = (
            ('parsing_profile', 'validation_json', None, 'profile_evidence'),
            ('parsing_profile', 'generation_json', None, 'profile_evidence'),
            ('ai_analysis', 'input_json', 'job_id', 'ai_evidence'),
            ('ai_analysis', 'response_json', 'job_id', 'ai_evidence'),
            ('ai_analysis', 'validation_json', 'job_id', 'ai_evidence'),
            ('incident', 'metrics_json', 'job_id', 'incident_evidence'),
        )
        for table, column, owner, reason in sources:
            sql = f'SELECT 1 FROM {table} AS r,json_tree(r.{column}) AS ref WHERE ref.key=\'job_id\' AND ref.value=?'
            args = [job_id]
            if owner:
                sql += f' AND r.{owner}<>?'
                args.append(job_id)
            if table == 'ai_analysis':  # -372: cited only as a sample of the applied baseline -> the baseline check below
                sql += (" AND NOT EXISTS (SELECT 1 FROM json_each(r.input_json,'$.context.baseline.included_samples') AS s"
                        " WHERE json_extract(s.value,'$.job_id')=?)")
                args.append(job_id)
            if unit.scalar(sql + ' LIMIT 1', args):
                in_use(reason)
        # -372: training samples (included or excluded rows, metrics citations) come last so the warning never
        # hides another reason. Detaching keeps the immutable baseline; only this job's sample rows go.
        if detach_baselines:
            return
        baselines = unit.fetchall('''SELECT baseline_id,module_id,recipe,process_type,version FROM normal_baseline AS b
            WHERE baseline_id IN (SELECT baseline_id FROM baseline_execution WHERE job_id=?)
            OR EXISTS (SELECT 1 FROM json_tree(b.metrics_json) AS ref WHERE ref.key='job_id' AND ref.value=?)
            ORDER BY module_id,recipe,process_type,version,baseline_id''', (job_id, job_id))
        if baselines:
            in_use('baseline_sample', [ErrorDetail(field='baseline', reason=encode_json(b)) for b in baselines])

    def _erase(self, unit, job_id):
        for table in ('ai_analysis', 'incident_evidence', 'event_link', 'incident'):
            unit.execute('DELETE FROM ' + table + ' WHERE job_id=?', (job_id,))
        unit.execute('UPDATE parsed_event SET execution_id=NULL WHERE job_id=?', (job_id,))
        unit.execute('UPDATE execution SET start_event_id=NULL,end_event_id=NULL,parent_execution_id=NULL WHERE job_id=?', (job_id,))
        for table in ('execution', 'parsed_event', 'log_file', 'analysis_job'):
            unit.execute('DELETE FROM ' + table + ' WHERE job_id=?', (job_id,))

    def delete(self, job_id, detach_baselines=False):
        # Same lock order as settings edits / job admission. Settings references
        # cannot change between validation and the writer commit.
        with self.settings.guard:
            self.settings.get()
            def save(unit):
                self._check(unit, job_id, detach_baselines)
                if detach_baselines:  # prune never passes it: automatic retention keeps every sample job
                    unit.execute('DELETE FROM baseline_execution WHERE job_id=?', (job_id,))
                self._erase(unit, job_id)
            self.database.write(save)
        self.invalidate(job_id)

    def prune(self):
        with self.settings.guard:
            settings, _ = self.settings.get()
            def save(unit):
                with unit.query_budget(self.query_seconds):
                    rows = unit.fetchall("SELECT job_id FROM analysis_job WHERE status IN ('completed','failed','cancelled') "
                        f'ORDER BY {CREATED_KEY},job_id LIMIT ?', (self.max_scan + 1,))
                if len(rows) > self.max_scan:
                    budget_exceeded()
                excess = len(rows) - settings.retention_count
                deleted = []
                for row in rows:
                    if excess <= 0:
                        break
                    try:
                        self._check(unit, row['job_id'])
                    except ApiError as error:
                        if error.status_code != 409:
                            raise
                        continue
                    self._erase(unit, row['job_id'])
                    deleted.append(row['job_id'])
                    excess -= 1
                return deleted
            deleted = self.database.write(save)
        for job_id in deleted:
            self.invalidate(job_id)
        return deleted

    async def close(self):
        self.closed = True
        self.wake.set()
        if self.task is not None:
            await self.task
        with self.guard:
            self.paging.close()
