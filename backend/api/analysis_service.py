"""Explicit asynchronous AI requests with owned tasks and cancellation fences."""
import asyncio
from dataclasses import dataclass, field
import time

from pydantic import BaseModel, ValidationError

from api.analysis_models import AnalysisResponse, AnalysisSummaryPage
from api.analysis_provider import AnalysisPlan, AnalysisValidation, CONTEXT_TOKENS, OUTPUT_TOKENS
from api.analysis_repository import AnalysisRepository, MESSAGES, duplicate
from api.catalog_paging import digest, invalid_cursor
from api.errors import ApiError
from api.execution_service import ExecutionService


class RequestCancelled(Exception):
    pass


def parsed(model, value):
    return model.model_validate(value.model_dump(by_alias=True) if isinstance(value, BaseModel) else value)


@dataclass(eq=False)
class Work:
    key: tuple
    deadline: float
    analysis_id: str | None = None
    signal: asyncio.Event = field(default_factory=asyncio.Event)
    children: set = field(default_factory=set)
    coordinator_done: bool = False
    cancel_code: str = 'USER_CANCELLED'


class AnalysisService:
    def __init__(self, database, settings, provider=None, *, timeout_s=120):
        self.database, self.settings, self.provider = database, settings, provider
        self.repository = AnalysisRepository(database)
        self.budget = ExecutionService(database)
        self.timeout_s = min(timeout_s, 120)
        self.max_active = 8
        self.max_history = 5000
        self.closed = False
        self.owned = {}
        self.admissions = set()
        self.tasks = set()
        self.publications = set()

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
            context = self.repository.context(unit, job_id, incident_id, purpose, settings.defaults.max_evidence_lines)
            self.repository.available(unit, job_id, incident_id, purpose)
        if not settings.defaults.ai_enabled:
            raise ApiError(409, 'AI_DISABLED', '설정에서 AI 사용을 허용한 뒤 요청하세요.')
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
            work = Work(key, time.monotonic() + self.timeout_s)
            self.owned[key] = work
            context, settings, tag = await asyncio.to_thread(self._context, job_id, incident_id, body.purpose)
            if self.provider is None:
                raise ApiError(503, 'AI_UNAVAILABLE', MESSAGES['AI_UNAVAILABLE'], retryable=True)
            try:
                raw = await self._invoke(work, self.provider.prepare(context.model_copy(deep=True), max_output_tokens=OUTPUT_TOKENS))
                plan = parsed(AnalysisPlan, raw)
            except (TimeoutError, RequestCancelled):
                raise ApiError(504, 'AI_TIMEOUT', MESSAGES['AI_TIMEOUT'], retryable=True) from None
            except Exception:
                raise ApiError(503, 'AI_UNAVAILABLE', MESSAGES['AI_UNAVAILABLE'], retryable=True) from None
            if plan.input_tokens + OUTPUT_TOKENS > CONTEXT_TOKENS:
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

    @staticmethod
    def check_response(context, response):
        allowed = {}
        for item in context.evidence:
            event = item.record.event
            allowed[(item.record.job_id, event.event_id)] = dict(source_root=event.source_root,
                source_file=event.source_file, line_no=event.line_no, ts=event.ts)
        citations = set()
        for citation in response.evidence:
            key = (citation.job_id, citation.event_id)
            if key in citations or key not in allowed or any(getattr(citation, k) != v for k, v in allowed[key].items()):
                raise ValueError('Invalid citation.')
            citations.add(key)
        groups = [v.evidence_refs for v in response.observed_facts + response.suspected_points] + [response.selection_evidence_refs]
        if any((ref.job_id, ref.event_id) not in citations for group in groups for ref in group):
            raise ValueError('Claim references missing evidence.')
        if context.purpose != 'explanation' and (response.classification is None or not (response.selection_reason or '').strip() or not response.selection_evidence_refs):
            raise ValueError('Selection requires cited classification.')
        if context.purpose == 'explanation' and response.classification is not None:
            raise ValueError('Use a selection purpose to classify.')
        if ((response.usage.input_tokens is not None and response.usage.input_tokens + OUTPUT_TOKENS > CONTEXT_TOKENS)
                or (response.usage.output_tokens is not None and response.usage.output_tokens > OUTPUT_TOKENS)):
            raise ValueError('Provider exceeded declared token budget.')

    async def _run(self, work, context, plan):
        response = None
        validation = {'schema': 'not_checked', 'citations': 'not_checked'}
        try:
            if work.signal.is_set() or not await self.repository.start(context.job_id, work.analysis_id):
                raise RequestCancelled()
            raw = await self._invoke(work, self.provider.generate(context.model_copy(deep=True), plan.model_copy(deep=True), max_output_tokens=OUTPUT_TOKENS))
            validation['schema'] = 'failed'
            candidate = parsed(AnalysisResponse, raw)
            validation['schema'] = 'passed'
            if len(candidate.model_dump_json().encode('utf-8')) > self.repository.max_bytes:
                raise ValueError('Response too large.')
            response = candidate
            validation['citations'] = 'failed'
            self.check_response(context, response)
            validation['citations'] = 'not_checked'
            raw_report = await self._invoke(work, self.provider.validate(context.model_copy(deep=True), plan.model_copy(deep=True), response.model_copy(deep=True)))
            provider_report = parsed(AnalysisValidation, raw_report)
            validation = provider_report.model_dump(by_alias=True)
            if provider_report.schema_result != 'passed' or provider_report.citations != 'passed':
                raise ValueError('Validation failed.')
            await self.repository.finish(context, work.analysis_id, 'completed', response=response, validation=validation)
        except RequestCancelled:
            await self.repository.finish(context, work.analysis_id, 'cancelled', code=work.cancel_code, response=response, validation=validation)
        except asyncio.CancelledError:
            await self.repository.finish(context, work.analysis_id, 'cancelled', code='APP_SHUTDOWN', response=response, validation=validation)
            raise
        except TimeoutError:
            await self.repository.finish(context, work.analysis_id, 'failed', code='AI_TIMEOUT', response=response, validation=validation)
        except (ValidationError, ValueError, TypeError, KeyError):
            await self.repository.finish(context, work.analysis_id, 'failed', code='AI_RESPONSE_INVALID', response=response, validation=validation)
        except ApiError:
            await self.repository.finish(context, work.analysis_id, 'failed', code='SOURCE_CHANGED', response=response, validation=validation)
        except Exception:
            await self.repository.finish(context, work.analysis_id, 'failed', code='AI_UNAVAILABLE', response=response, validation=validation)

    def get(self, job_id, analysis_id):
        with self.budget.snapshot() as unit:
            value = self.repository.get_unit(unit, job_id, analysis_id)
            self.budget.bounded(value)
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
