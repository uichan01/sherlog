"""Explicit asynchronous AI requests with owned tasks and cancellation fences."""
import asyncio
from dataclasses import dataclass, field
import time
import sqlite3

from pydantic import BaseModel, ValidationError

from parsing import debug_log
from api.analysis_models import AnalysisProgress, AnalysisResponse, AnalysisSummaryPage
from api.analysis_provider import AnalysisPlan, AnalysisValidation, AnalysisInputInvalid, CONTEXT_TOKENS, OUTPUT_TOKENS
from api.analysis_repository import AnalysisRepository, MESSAGES, duplicate
from api.catalog_paging import digest, invalid_cursor
from api.errors import ApiError
from api.execution_service import ExecutionService
from api.evidence_packet import verify_plan
from api.evidence_validation import EvidenceInvalid, verify_response, verify_reviews
from storage.errors import StorageError
from api.job_repository import now


class RequestCancelled(Exception):
    pass


def parsed(model, value):
    return model.model_validate(value.model_dump(by_alias=True) if isinstance(value, BaseModel) else value)


@dataclass(eq=False)
class Work:
    key: tuple
    deadline: float
    provider: object | None = None
    analysis_id: str | None = None
    signal: asyncio.Event = field(default_factory=asyncio.Event)
    children: set = field(default_factory=set)
    coordinator_done: bool = False
    cancel_code: str = 'USER_CANCELLED'
    progress: AnalysisProgress = field(default_factory=lambda: AnalysisProgress(stage='queued', percent=0))


class AnalysisService:
    def __init__(self, database, settings, provider=None, *, timeout_s=None, output_tokens=None):
        self.database, self.settings, self.provider = database, settings, provider
        self.repository = AnalysisRepository(database)
        self.budget = ExecutionService(database)
        limit = getattr(provider, 'timeout_s', 120)
        self.timeout_s = min(timeout_s if timeout_s is not None else limit, limit)
        self.output_tokens = getattr(provider, 'output_tokens', OUTPUT_TOKENS) if output_tokens is None else output_tokens
        if type(self.output_tokens) is not int or not 1 <= self.output_tokens <= 30000:
            raise ValueError('Invalid reserved output budget.')
        self.max_active = 8
        self.max_history = 5000
        self.closed = False
        self.owned = {}
        self.admissions = set()
        self.tasks = set()
        self.publications = set()
        self.storage_failures = set()

    async def _finish(self, context, analysis_id, status, **kwargs):
        for attempt in range(3):
            try:
                await self.repository.finish(context, analysis_id, status, **kwargs)
                return
            except (StorageError, sqlite3.Error, OSError):
                if attempt < 2:
                    await asyncio.sleep(.05 * 2**attempt)
        # Never claim completion when durable publication failed. A later read
        # retries the small failed-state write; app startup also recovers active jobs.
        self.storage_failures.add((context.job_id, analysis_id))

    @staticmethod
    def _set_progress(work, stage, percent, round_no=None, total_rounds=None):
        if work.signal.is_set() or percent < work.progress.percent:
            return
        work.progress = AnalysisProgress(stage=stage, percent=percent,
            round=round_no, total_rounds=total_rounds)

    def _release(self, work):
        if work.coordinator_done and not work.children and self.owned.get(work.key) is work:
            self.owned.pop(work.key)

    async def _invoke(self, work, operation):
        if work.signal.is_set() or time.monotonic() >= work.deadline:
            operation.close()
            if work.signal.is_set():
                raise RequestCancelled()
            raise TimeoutError()
        task = asyncio.create_task(operation)
        work.children.add(task)
        def done(task):
            work.children.discard(task)
            if not task.cancelled():
                task.exception()  # Never log provider exceptions or credentials.
            self._release(work)
        task.add_done_callback(done)
        cancelled = asyncio.create_task(work.signal.wait())
        try:
            completed, _ = await asyncio.wait({task, cancelled}, timeout=max(0, work.deadline - time.monotonic()), return_when=asyncio.FIRST_COMPLETED)
            if work.signal.is_set():
                raise RequestCancelled()
            if task not in completed:
                raise TimeoutError()
            if task.cancelled():
                raise RuntimeError('Provider cancelled its operation.')
            return task.result()
        finally:
            cancelled.cancel()
            await asyncio.gather(cancelled, return_exceptions=True)
            if not task.done() and not task.cancelling():
                task.cancel()

    def _context(self, job_id, incident_id, purpose):
        settings, tag = self.settings.get()
        with self.budget.snapshot() as unit:
            context = self.repository.context(unit, job_id, incident_id, purpose, settings.defaults.max_evidence_lines,
                defer_statistical=getattr(self.provider, 'engine', None) == 'toby')
            self.repository.available(unit, job_id, incident_id, purpose)
        return context, settings, tag

    async def create(self, job_id, incident_id, body):
        if self.closed:
            raise ApiError(503, 'NOT_READY', 'AI 요청 접수가 종료되었습니다.', retryable=True)
        admission = asyncio.current_task()
        self.admissions.add(admission)
        work = None
        delegated = False
        try:
            key = (job_id, incident_id, body.purpose)
            owned = self.owned.get(key)
            if owned is not None:
                if owned.analysis_id is not None:
                    duplicate(owned.analysis_id)
                raise ApiError(503, 'BUSY', '같은 목적의 AI 요청을 준비 중입니다.', retryable=True)
            if len(self.owned) >= self.max_active:
                raise ApiError(503, 'BUSY', 'AI 요청 한도를 초과했습니다. 잠시 후 다시 요청하세요.', retryable=True)
            work = Work(key, time.monotonic() + self.timeout_s, provider=self.provider)
            self.owned[key] = work
            context, settings, tag = await asyncio.to_thread(self._context, job_id, incident_id, body.purpose)
            if work.provider is None:
                raise ApiError(503, 'AI_UNAVAILABLE', MESSAGES['AI_UNAVAILABLE'], retryable=True)
            try:
                if getattr(work.provider, 'engine', None) == 'toby':
                    if body.purpose != 'explanation':
                        raise ApiError(409, 'PURPOSE_NOT_SUPPORTED', 'Toby는 선택 사건의 원인 설명만 지원합니다.')
                    plan = work.provider.metadata()
                else:
                    raw = await self._invoke(work, work.provider.prepare(context.model_copy(deep=True), max_output_tokens=self.output_tokens))
                    plan = parsed(AnalysisPlan, raw)
                    verify_plan(context, plan, self.output_tokens)
            except (TimeoutError, RequestCancelled):
                raise ApiError(504, 'AI_TIMEOUT', MESSAGES['AI_TIMEOUT'], retryable=True) from None
            except ApiError as error:
                if error.code == 'PURPOSE_NOT_SUPPORTED':
                    raise
                if error.status_code == 413 and error.code in ('EVIDENCE_BUDGET_EXCEEDED', 'TOKEN_BUDGET_EXCEEDED'):
                    raise
                raise ApiError(503, 'AI_UNAVAILABLE', MESSAGES['AI_UNAVAILABLE'], retryable=True) from None
            except Exception:
                debug_log.exception('ai_analysis_tokens')
                raise ApiError(503, 'AI_UNAVAILABLE', MESSAGES['AI_UNAVAILABLE'], retryable=True) from None
            if plan.input_tokens + plan.output_tokens > CONTEXT_TOKENS:
                raise ApiError(413, 'TOKEN_BUDGET_EXCEEDED', '전체 프롬프트와 예약 출력이 30000토큰을 초과합니다.')
            def commit():
                with self.settings.guard:
                    if self.closed:
                        raise ApiError(503, 'NOT_READY', 'AI 요청 접수가 종료되었습니다.')
                    if self.settings.get()[1] != tag:
                        raise ApiError(409, 'SOURCE_CHANGED', '설정이 변경되었습니다. 다시 요청하세요.')
                    def save(unit):
                        with unit.query_budget(self.budget.query_seconds):
                            return self.repository.insert(unit, context, plan, settings.defaults.max_evidence_lines)
                    return self.database.write(save)
            # A server-owned task owns BOTH commit and dispatch. AnyIO's level
            # cancellation may repeatedly interrupt the HTTP task's cleanup;
            # that task must never be responsible for dispatching accepted work.
            async def publish():
                dispatched = False
                try:
                    result = await asyncio.to_thread(commit)
                    work.analysis_id = result.analysis_id
                    self._dispatch(work, context, plan)
                    dispatched = True
                    return result
                finally:
                    if not dispatched:
                        work.coordinator_done = True
                        self._release(work)
            publication = asyncio.create_task(publish())
            self.publications.add(publication)
            def published(task):
                self.publications.discard(task)
                if not task.cancelled():
                    task.exception()
            publication.add_done_callback(published)
            delegated = True
            return await asyncio.shield(publication)  # Exact queued snapshot.
        finally:
            self.admissions.discard(admission)
            if work is not None and not delegated:
                work.coordinator_done = True
                self._release(work)

    def _dispatch(self, work, context, plan):
        task = asyncio.create_task(self._run(work, context, plan))
        self.tasks.add(task)
        def done(task):
            self.tasks.discard(task)
            if not task.cancelled():
                task.exception()
            work.coordinator_done = True
            self._release(work)
        task.add_done_callback(done)

    async def _run(self, work, context, plan):
        response = None
        toby_failures = ()
        validation = {k: 'not_checked' for k in ('schema', 'citations', 'numbers', 'claims')}
        try:
            if work.signal.is_set() or not await self.repository.start(context.job_id, work.analysis_id):
                raise RequestCancelled()
            self._set_progress(work, 'preparing_input', 5)
            if getattr(work.provider, 'engine', None) == 'toby':
                # Backend-only preview deployments do not install the AI package.
                from ai.toby.failures import TobyFailure
                toby_failures = (TobyFailure,)
                from api.toby_response import public_response, validation_report, verify_stored_sources
                loop = asyncio.get_running_loop()
                def progress(stage, percent, round_no=None, total_rounds=None):
                    try:
                        loop.call_soon_threadsafe(self._set_progress, work, stage, percent, round_no, total_rounds)
                    except RuntimeError:
                        pass  # An interrupted server cannot publish stale progress.
                result = await self._invoke(work, work.provider.explain(self.database, context, work.deadline, progress=progress))
                self._set_progress(work, 'validating', 95)
                await self.repository.attach_toby_audit(context.job_id, work.analysis_id, result)
                response = public_response(result)
                if len(response.model_dump_json().encode('utf-8')) > self.repository.max_bytes:
                    raise TobyFailure('EVIDENCE_BUDGET_EXCEEDED')
                await asyncio.to_thread(verify_stored_sources, self.database, context.job_id, response)
                validation = validation_report()
                await self._finish(context, work.analysis_id, 'completed', response=response, validation=validation)
                return
            raw = await self._invoke(work, work.provider.generate(context.model_copy(deep=True), plan.model_copy(deep=True), max_output_tokens=plan.output_tokens))
            validation['schema'] = 'failed'
            candidate = parsed(AnalysisResponse, raw)
            validation['schema'] = 'passed'
            if len(candidate.model_dump_json().encode('utf-8')) > self.repository.max_bytes:
                raise ValueError('Response too large.')
            response = candidate
            conflicts = verify_response(context, plan, response)
            validation.update(citations='passed', numbers='passed')
            validation.update(source_conflicts=conflicts, conflict_count=len(conflicts))
            raw_report = await self._invoke(work, work.provider.validate(context.model_copy(deep=True), plan.model_copy(deep=True), response.model_copy(deep=True)))
            provider_report = parsed(AnalysisValidation, raw_report)
            validation.update(provider_report.model_dump(by_alias=True))
            if provider_report.review_version != plan.review_version:
                raise EvidenceInvalid('claims')
            if any(validation.get(k) != 'passed' for k in ('schema', 'citations', 'numbers', 'claims')):
                raise ValueError('Validation failed.')
            verify_reviews(response, provider_report.reviews)
            await self._finish(context, work.analysis_id, 'completed', response=response, validation=validation)
        except RequestCancelled:
            await self._finish(context, work.analysis_id, 'cancelled', code=work.cancel_code, response=response, validation=validation)
        except asyncio.CancelledError:
            await self._finish(context, work.analysis_id, 'cancelled', code='APP_SHUTDOWN', response=response, validation=validation)
            raise
        except TimeoutError:
            await self._finish(context, work.analysis_id, 'failed', code='AI_TIMEOUT', response=response, validation=validation)
        except EvidenceInvalid as error:
            validation[error.stage] = 'failed'
            await self._finish(context, work.analysis_id, 'failed', code='AI_RESPONSE_INVALID', response=response, validation=validation)
        except AnalysisInputInvalid as error:
            await self._finish(context, work.analysis_id, 'failed',
                code='AI_INPUT_INVALID: ' + str(error)[:2000], response=response, validation=validation)
        except toby_failures as error:
            await self._finish(context, work.analysis_id, 'failed', code=error.code,
                                         response=response, validation=validation)
        except (StorageError, sqlite3.Error, OSError):
            await self._finish(context, work.analysis_id, 'failed', code='AI_STORAGE_FAILED', validation=validation)
        except (ValidationError, ValueError, TypeError, KeyError):
            await self._finish(context, work.analysis_id, 'failed', code='AI_RESPONSE_INVALID', response=response, validation=validation)
        except ApiError as error:
            code = (error.code if error.code in ('SOURCE_CHANGED', 'EVIDENCE_TOO_LARGE',
                    'TOKEN_BUDGET_EXCEEDED', 'EVIDENCE_BUDGET_EXCEEDED') else 'AI_INPUT_INVALID')
            await self._finish(context, work.analysis_id, 'failed', code=code, response=response, validation=validation)
        except Exception:
            debug_log.exception('ai_analysis')
            await self._finish(context, work.analysis_id, 'failed', code='AI_UNAVAILABLE', response=response, validation=validation)

    def get(self, job_id, analysis_id):
        failed_storage = (job_id, analysis_id) in self.storage_failures
        if failed_storage:
            try:
                self.database.write(lambda unit: unit.execute(
                    "UPDATE ai_analysis SET status='failed',response_json=NULL,error_message='AI_STORAGE_FAILED',finished_at=? WHERE job_id=? AND analysis_id=? AND status IN ('queued','running')",
                    (now(), job_id, analysis_id)))
                self.storage_failures.discard((job_id, analysis_id))
                failed_storage = False
            except (StorageError, sqlite3.Error, OSError):
                pass
        with self.budget.snapshot() as unit:
            value = self.repository.get_unit(unit, job_id, analysis_id)
            if failed_storage and value.status in ('queued', 'running'):
                return value.model_copy(update=dict(status='failed', response=None, progress=None,
                    finished_at=now(), error_message='AI_STORAGE_FAILED: ' + MESSAGES['AI_STORAGE_FAILED']))
            self.budget.bounded(value)
            if value.status in ('queued', 'running'):
                work = next((item for item in self.owned.values()
                    if item.key[0] == job_id and item.analysis_id == analysis_id), None)
                if work is not None:
                    value = value.model_copy(update={'progress':work.progress})
            return value

    def list(self, job_id, incident_id, limit, cursor):
        with self.budget.snapshot() as unit:
            rows = self.repository.history(unit, job_id, incident_id, self.max_history)
            binding = digest(dict(path='analyses', job=job_id, incident=incident_id, limit=limit))
            signature = digest([r.model_dump() for r in rows])
            anchor, direction = self.budget._resolve(cursor, binding, signature) if cursor else (None, 'after')
            start, end = 0, min(limit, len(rows))
            if anchor:
                index = anchor[0] - 1
                if index >= len(rows) or rows[index].analysis_id != anchor[1]:
                    invalid_cursor()
                start, end = (index + 1, min(index + 1 + limit, len(rows))) if direction == 'after' else (max(0, index - limit), index)
            previous = following = None
            if start < end:
                if start:
                    previous = self.budget._cursor(binding, signature, [start + 1, rows[start].analysis_id], 'before')
                if end < len(rows):
                    following = self.budget._cursor(binding, signature, [end, rows[end - 1].analysis_id], 'after')
            result = AnalysisSummaryPage(items=rows[start:end], page=dict(next_cursor=following, previous_cursor=previous, provisional=False))
            self.budget.bounded(result)
            return result

    async def cancel(self, job_id, analysis_id):
        result, status = await self.repository.cancel(job_id, analysis_id)
        if status == 202:
            for work in tuple(self.owned.values()):
                if work.key[0] == job_id and work.analysis_id == analysis_id:
                    work.signal.set()
        return result, status

    async def close(self):
        self.closed = True
        for work in tuple(self.owned.values()):
            work.cancel_code = 'APP_SHUTDOWN'
            work.signal.set()
        admissions = tuple(self.admissions)
        for task in admissions:
            if not task.cancelling():
                task.cancel()
        await asyncio.gather(*admissions, return_exceptions=True)
        await asyncio.gather(*tuple(self.publications), return_exceptions=True)
        # Adapters must cooperate with cancellation, including their HTTP client.
        await asyncio.gather(*tuple(self.tasks), return_exceptions=True)
        children = {task for work in self.owned.values() for task in work.children}
        for task in children:
            if not task.cancelling():
                task.cancel()
        await asyncio.gather(*children, return_exceptions=True)
        self.budget.close()
