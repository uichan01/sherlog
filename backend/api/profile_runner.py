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
            raise ApiError(503, 'BUSY', '다른 프로파일 검증(AI 프로파일 생성의 시험 파싱 포함)이 진행 중입니다. 끝난 뒤 다시 시도하세요.',
                           retryable=True)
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
                           # -609: the validate screen picks its files itself; only AI generation lets the user choose
                           action='공유 폴더라면 네트워크 연결을 확인하고 다시 시도하세요. AI 프로파일 생성 중이었다면 표본 파일 수를 줄여 다시 생성하세요.') from None
        finally:
            cancel.set()
            await asyncio.gather(work, return_exceptions=True)
            self.active = False

    async def run_full(self, jobs, profile, aliases):
        if self.closed or self.active:
            raise ApiError(503, 'BUSY', '다른 프로파일 검증(AI 프로파일 생성의 시험 파싱 포함)이 진행 중입니다. 끝난 뒤 다시 시도하세요.',
                           retryable=True)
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
                           # -609: the period is always the one selected date; it cannot be narrowed
                           action='선택한 날짜의 파일이 아주 많거나 공유 폴더가 느릴 때 생깁니다. 네트워크 연결을 확인하고 다시 시험하세요.') from None
        finally:
            cancel.set()
            await asyncio.gather(work, return_exceptions=True)
            self.active = False
