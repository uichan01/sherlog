"""Admission and executor ownership; real DATA/BE execution belongs to -84."""
import asyncio
import threading

from api.catalog_paging import CatalogPaging,digest,stale
from api.catalog_service import date_value
from api.errors import ApiError
from api.job_models import JobFile,JobFilePage
from api.job_repository import ACTIVE,JobCancelled,JobRepository
from api.profile_repository import load_profile,row_for
from api.settings_service import find_module,module_scope
from parsing import debug_log


MAX_RUNNING = 3


class JobContext:
    """Trusted executor port. All code-result writes go through batch boundaries."""
    def __init__(self, service, job_id, cancellation):
        self.service=service;self.job_id=job_id;self.cancellation=cancellation

    async def checkpoint(self):
        await self.service.repository.batch(self.job_id,lambda unit,row:None)

    async def advance(self, status, stage, progress):
        await self.service.repository.advance(self.job_id,status,stage,progress)

    async def put_file(self, file):
        await self.service.repository.put_file(self.job_id,JobFile.model_validate(file))

    async def put_files(self, files):
        await self.service.repository.put_files(self.job_id,[JobFile.model_validate(file) for file in files])

    async def catalog_complete(self, *, start=None, end=None, unknown_files=()):
        await self.service.repository.catalog_complete(self.job_id,start,end,unknown_files=unknown_files)

    async def write_batch(self, callback):
        return await self.service.repository.batch(self.job_id,lambda unit,row:callback(unit,self.job_id))

    async def persist_files(self, source, *, limits=None):
        from api.event_ingest import EventIngest
        return await EventIngest(self, limits).consume(source)

    async def persist_parsed_files(self, jobs, profile, *, limits=None, **options):
        from api.event_ingest import data_results
        return await self.persist_files(data_results(jobs, profile, **options), limits=limits)

    def event_batches(self, file_id, *, fields=None, limits=None):
        from api.event_ingest import DEFAULT_FIELDS, iter_file_batches
        return iter_file_batches(self, file_id, fields=DEFAULT_FIELDS if fields is None else fields, limits=limits)

    def file_pipeline(self, *, limits=None, report_progress=False):
        from api.file_pipeline import FilePipeline
        return FilePipeline(self, limits=limits, report_progress=report_progress)

    async def complete(self, *, required_ok):
        await self.service.repository.complete(self.job_id,required_ok=required_ok)

    async def issue(self, code, message, *, source_root=None):
        from api.job_repository import add_issue
        from storage import encode_json
        # This is a trusted code port: only reviewed codes/messages, never str(error).
        def save(unit,row):
            error=add_issue(row,code,message);error['issues'][-1]['source_root']=source_root
            unit.execute('UPDATE analysis_job SET error_json=? WHERE job_id=?',(encode_json(error),self.job_id))
        await self.service.repository.batch(self.job_id,save)


class JobService:
    def __init__(self, database, settings, catalog, executor=None):
        self.database=database;self.settings=settings;self.catalog=catalog;self.executor=executor
        self.repository=JobRepository(database)
        self.tasks={};self.signals={};self.admissions=set();self.closed=False
        self.paging=CatalogPaging();self.guard=threading.RLock()
        self.on_terminal=None
        self.file_stages={}

    def initialize(self):
        return self.repository.interrupt()

    async def create(self, body):
        if self.closed:
            raise ApiError(503,'NOT_READY','작업 접수가 종료되었습니다.',retryable=True)
        task=asyncio.current_task();self.admissions.add(task)
        try:
            date_value(body.target_date)
            settings,tag=self.settings.get()
            module=find_module(settings,body.module_id)
            with self.database.reader() as unit:
                self.repository.capacity(unit,module.module_id,body.target_date,body.mode)
                profile=load_profile(row_for(unit,body.profile_version))
                if profile.status!='approved':raise ApiError(409,'PROFILE_NOT_APPROVED','승인된 프로파일을 선택하세요.')
            roots,aliases=module_scope(settings,module)
            issues=[]
            for source,root in roots.items():
                if source=='alarm' and body.mode=='process_index':continue
                try:
                    self.catalog._result(await self.catalog.runner.run({'operation':'check','template':root['path_template']}))
                except ApiError:
                    if source!='alarm' or not body.allow_alarm_unavailable:raise
                    issues.append({'stage':'catalog','source_root':'alarm','code':'ALARM_UNAVAILABLE','message':'알람 루트에 접근할 수 없어 미관측 경고를 수락했습니다.'})
            # Snapshot the names: history keeps showing them after a rename or module deletion.
            config={'mode':body.mode,'equipment_id':module.equipment_id,'pm':module.pm,'roots':roots,'pm_aliases':aliases,
                    'baselines':[b.model_dump(mode='json') for b in body.baselines],
                    'policy':settings.defaults.model_dump(mode='json'),'observation_start':None,'observation_end':None,
                    'allow_alarm_unavailable':body.allow_alarm_unavailable,'_lifecycle':{'catalog_complete':False}}
            def commit():
                with self.settings.guard:
                    if self.closed:raise ApiError(503,'NOT_READY','작업 접수가 종료되었습니다.')
                    if self.settings.get()[1]!=tag:raise ApiError(409,'SOURCE_CHANGED','설정이 변경되었습니다. 다시 요청하세요.')
                    # awaiting_executor only when nothing will ever run it; otherwise it waits its turn.
                    stage='awaiting_executor' if self.executor is None else 'waiting_turn'
                    return self.database.write(lambda unit:self.repository.insert(unit,body,module.module_id,config,issues,stage))
            # A short accepted commit completes even if HTTP disconnects. Shutdown
            # waits for admissions before touching active rows or closing the DB.
            work=asyncio.create_task(asyncio.to_thread(commit))
            try:job_id=await asyncio.shield(work)
            except asyncio.CancelledError:
                await asyncio.gather(work,return_exceptions=True)
                if not work.cancelled() and work.exception() is None:
                    self._pump()
                raise
            self._pump()
            return self.repository.get(job_id)
        finally:self.admissions.discard(task)

    def _pump(self):
        """Fill independent execution slots in admission order on the event loop.

        A dispatched task can still have a queued DB row until start() commits.
        Reserve its slot in tasks immediately and exclude it from later picks.
        """
        if self.executor is None or self.closed:return
        while len(self.tasks)<MAX_RUNNING:
            job_id=self.repository.next_queued(excluding=self.tasks)
            if job_id is None:return
            signal=asyncio.Event();self.signals[job_id]=signal
            task=asyncio.create_task(self._run(job_id,signal));self.tasks[job_id]=task
            def done(task, job_id=job_id):
                self.tasks.pop(job_id,None);self.signals.pop(job_id,None)
                if not task.cancelled():task.exception()
                if self.on_terminal is not None:self.on_terminal()
                self._pump()
            task.add_done_callback(done)

    async def _run(self, job_id, signal):
        try:
            await self.repository.start(job_id)
            await self.executor(JobContext(self,job_id,signal))
            if self.repository.get(job_id).status in ACTIVE:
                await self.repository.fail(job_id,'EXECUTOR_INCOMPLETE','실행기가 필수 종료 판정을 제공하지 않았습니다.')
        except JobCancelled:pass
        except asyncio.CancelledError:raise
        except Exception:
            debug_log.exception('job_run')
            await self.repository.fail(job_id)

    async def cancel(self, job_id):
        accepted=await self.repository.cancel(job_id)
        signal=self.signals.get(job_id)
        if signal is not None:signal.set()
        result=self.repository.get(job_id)
        if result.status not in ACTIVE and self.on_terminal is not None:self.on_terminal()
        return result,202 if accepted else 200

    def invalidate(self, job_id):
        with self.guard:
            for sid,snapshot in tuple(self.paging.snapshots.items()):
                if snapshot.context==job_id:self.paging.snapshots.pop(sid,None)

    def files(self, job_id, limit, cursor):
        with self.guard:
            binding=digest({'endpoint':'job-files','job_id':job_id,'limit':limit})
            snapshot=None;offset=0
            if cursor is not None:sid,offset,snapshot=self.paging.resolve(cursor,binding,limit)
            items=self.repository.files(job_id);signature=digest(items)
            if snapshot is not None:
                if signature!=snapshot.signature:stale()
            else:sid=self.paging.create(binding,job_id,signature,items)
            values,page=self.paging.page(sid,offset,limit)
            return JobFilePage(items=values,page=page)

    async def close(self):
        self.closed=True
        for signal in self.signals.values():signal.set()
        pending=tuple(self.admissions)
        for task in pending:
            if not task.cancelling():task.cancel()
        await asyncio.gather(*pending,return_exceptions=True)
        tasks=tuple(self.tasks.values())
        for task in tasks:
            if not task.cancelling():task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        # awrite's accepted units are drained by this writer unit, then rows
        # become terminal. Committed partial evidence is never deleted.
        await asyncio.to_thread(self.repository.interrupt,shutdown=True)
        with self.guard:self.paging.close()
