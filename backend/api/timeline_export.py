"""Preflight keys before headers, then short reads under a deletion lease."""
import csv
from io import StringIO
from itertools import islice
import threading
import time
import anyio

from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from api.catalog_paging import digest
from api.errors import ApiError
from api.execution_repository import budget_exceeded, invalid_evidence
from api.execution_service import ExecutionService
from api.job_repository import TERMINAL, job_row
from api.timeline_repository import TimelineRepository, key, normalize_filters

COLUMNS = ('job_id','event_id','source_root','source_file','line_no','ts','event_type','level','message')


def csv_record(values):
    def cell(value):
        if value is None:
            return ''
        if isinstance(value,str) and (value.lstrip(' \t\r\n\ufeff').startswith(('=','+','-','@')) or value.startswith(('\t','\r','\n'))):
            return "'" + value
        return value
    buffer = StringIO(newline='')
    csv.writer(buffer,lineterminator='\r\n').writerow([cell(value) for value in values])
    return buffer.getvalue().encode('utf-8')


class TimelineExportService:
    def __init__(self,database):
        self.database = database
        self.budget = ExecutionService(database)
        self.guard = threading.RLock()
        self.plans = set()
        self.closed = False
        self.max_exports = 2
        self.max_rows = 100000
        self.batch_size = 1024
        self.max_seconds = 120

    def prepare(self,job_id,process_id,filters):
        filters = normalize_filters(filters)
        with self.guard:
            if self.closed or len(self.plans)>=self.max_exports:
                raise ApiError(503,'BUSY','CSV 내보내기가 사용 중입니다. 잠시 후 다시 시도하세요.',retryable=True)
            plan = ExportPlan(self,job_id,process_id,filters)
            self.plans.add(plan)
        try:
            plan.prepare()
            return plan
        except BaseException:
            plan.close()
            raise

    def close(self):
        with self.guard:
            self.closed = True
            plans = list(self.plans)
        for plan in plans:
            plan.close()


class ExportPlan:
    def __init__(self,owner,job_id,process_id,filters):
        self.owner,self.job_id,self.process_id,self.filters = owner,job_id,process_id,filters
        self.guard = threading.RLock()
        self.closed = False
        self.leased = False
        self.bound = None
        self.read_count = 0
        self.expected = 0
        self.initial = []
        self.started = time.monotonic()
        self.timer = None

    def prepare(self):
        with self.guard:
            if self.closed:
                budget_exceeded()
            self.lease = self.owner.database.job_lease(self.job_id)
            self.lease.__enter__()
            self.leased = True
            with self.owner.budget.snapshot() as unit:
                job = job_row(unit,self.job_id)
                if job['status'] not in TERMINAL:
                    raise ApiError(409,'JOB_NOT_TERMINAL','CSV는 작업이 종료된 후 내보낼 수 있습니다.')
                repository = TimelineRepository(unit,self.job_id,self.process_id,self.filters)
                repository.batch_size = self.owner.batch_size
                self.signature = digest([job,repository.process])
                if self.filters['near_errors']:
                    count = sum(1 for _ in islice(repository.selected(),self.owner.max_rows+1))
                else:
                    bounds = repository.query(f'''SELECT count(*) AS n,
                        sum(x.ts IS NOT NULL AND NOT coalesce(strftime('%Y-%m-%dT%H:%M:%S',substr(x.ts,1,19),'+0 seconds')=substr(x.ts,1,19),0)) AS bad
                        FROM (SELECT e.event_id,e.ts {repository.source}
                        WHERE {repository.predicates(True,False)} LIMIT :max_keys) x''',max_keys=self.owner.max_rows+1)[0]
                    if bounds['bad']:
                        invalid_evidence()
                    count = bounds['n']
                if count>self.owner.max_rows:
                    raise ApiError(413,'EXPORT_TOO_LARGE','CSV는 최대 100000행입니다. 필터나 기간을 좁혀 주세요.')
                self.expected = count
            # Catch first-batch errors before StreamingResponse sends any header.
            if time.monotonic()-self.started>=self.owner.max_seconds:
                budget_exceeded()
            self.initial = self.next_batch()
            # Covers cancellation between sync route preparation and ASGI call.
            self.timer = threading.Timer(max(0,self.owner.max_seconds-(time.monotonic()-self.started)),self.close)
            self.timer.daemon = True
            self.timer.start()

    def next_batch(self):
        with self.guard:
            if self.closed or time.monotonic()-self.started>=self.owner.max_seconds:
                raise RuntimeError('CSV stream interrupted')
            with self.owner.budget.snapshot() as unit:
                job = job_row(unit,self.job_id)
                repository = TimelineRepository(unit,self.job_id,self.process_id,self.filters)
                if job['status'] not in TERMINAL or digest([job,repository.process])!=self.signature:
                    raise ApiError(409,'CURSOR_STALE','내보낼 작업이 변경되었습니다. 다시 시도하세요.')
                repository.batch_size = self.owner.batch_size
                take = min(self.owner.batch_size,self.expected-self.read_count+1)
                rows = list(islice(repository.selected(bound=self.bound),take))
                if self.read_count+len(rows)>self.expected or (not rows and self.read_count!=self.expected):
                    raise RuntimeError('Frozen export evidence changed')
                records = repository.hydrate(rows)
                if rows:
                    self.bound = key(rows[-1])
                self.read_count += len(rows)
                # All DB cursors and the read transaction close before return.
                return [{**{name: row[name] for name in COLUMNS if name not in ('line_no',)},
                         'line_no': int(row['event_id'].rsplit(':',1)[1])} for row in records]

    def close(self):
        with self.guard:
            if self.closed:
                return
            self.closed = True
            if self.timer is not None:
                self.timer.cancel()
            self.initial.clear()
            if self.leased:
                self.lease.__exit__(None,None,None)
                self.leased = False
        with self.owner.guard:
            self.owner.plans.discard(self)


class CsvResponse(StreamingResponse):
    def __init__(self,plan):
        self.plan = plan
        super().__init__(self.records(),media_type='text/csv',headers={
            'Content-Disposition':'attachment; filename="sherlog-timeline.csv"',
            'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

    async def records(self):
        try:
            if self.plan.closed:
                raise RuntimeError('CSV stream interrupted')
            yield b'\xef\xbb\xbf'+csv_record(COLUMNS)
            rows,self.plan.initial = self.plan.initial,[]
            while rows:
                for row in rows:
                    if self.plan.closed or time.monotonic()-self.plan.started>=self.plan.owner.max_seconds:
                        raise RuntimeError('CSV stream interrupted')
                    yield csv_record(row[name] for name in COLUMNS)
                rows = await run_in_threadpool(self.plan.next_batch)
        finally:
            self.plan.close()

    async def __call__(self,scope,receive,send):
        try:
            if self.plan.closed:
                raise RuntimeError('CSV stream interrupted')
            with anyio.fail_after(max(0,self.plan.owner.max_seconds-(time.monotonic()-self.plan.started))):
                await super().__call__(scope,receive,send)
        finally:
            # Also covers disconnect before the body generator ever starts.
            self.plan.close()
            await self.body_iterator.aclose()
