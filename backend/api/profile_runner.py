"""Run DATA validation in a coordinating thread; cancellation reaps its children."""
import asyncio
import multiprocessing
import threading

from api.errors import ApiError, budget_details
from parsing.validator import check_profile
from parsing.full_trial import trial_parse


class ProfileRunner:
    def __init__(self, *, timeout_s=30, total_timeout=60):
        self.timeout_s = timeout_s
        self.total_timeout = total_timeout
        self.active = False
        self.closed = False

    async def run(self, jobs, profile, aliases):
        if self.closed or self.active:
            raise ApiError(503, 'BUSY', '프로파일 검증이 진행 중입니다. 잠시 후 다시 시도하세요.', retryable=True)
        self.active = True
        cancel = threading.Event()
        work = asyncio.create_task(asyncio.to_thread(check_profile, jobs, profile, pm_aliases=aliases,
                                   max_lines=200, workers=2, timeout_s=self.timeout_s, cancel_event=cancel,
                                   mp_context=multiprocessing.get_context('spawn')))
        try:
            return await asyncio.wait_for(asyncio.shield(work), self.total_timeout)
        except TimeoutError:
            raise ApiError(503, 'QUERY_BUDGET_EXCEEDED', '프로파일 검증이 제한 시간 안에 끝나지 않았습니다.',
                           details=budget_details('validation_timeout'), retryable=True,
                           action='검증할 표본 파일 수를 줄여 다시 검증하세요.') from None
        finally:
            cancel.set()
            await asyncio.gather(work, return_exceptions=True)
            self.active = False

    async def run_full(self, jobs, profile, aliases):
        if self.closed or self.active:
            raise ApiError(503, 'BUSY', '프로파일 검증이 진행 중입니다.', retryable=True)
        self.active = True
        cancel = threading.Event()
        work = asyncio.create_task(asyncio.to_thread(trial_parse, jobs, profile, pm_aliases=aliases,
                                   workers=2, timeout_s=60, cancel_event=cancel,
                                   mp_context=multiprocessing.get_context('spawn')))
        try:
            return await asyncio.wait_for(asyncio.shield(work), 600)
        except TimeoutError:
            raise ApiError(503, 'QUERY_BUDGET_EXCEEDED', '전체 기간 시험 파싱이 제한 시간 안에 끝나지 않았습니다.',
                           details=budget_details('trial_timeout'), retryable=True,
                           action='분석 기간을 줄여 다시 시험하세요.') from None
        finally:
            cancel.set()
            await asyncio.gather(work, return_exceptions=True)
            self.active = False
