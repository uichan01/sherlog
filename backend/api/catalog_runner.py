"""Bounded child processes make blocked share/regex work cancellable."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys

from api.errors import ApiError, budget_details
from parsing import debug_log

WORKER = Path(__file__).with_name('catalog_worker.py')
MAX_BYTES = 8 * 1024 * 1024

# -569: one runner walks paths (catalog, module discovery, PM candidates), reads sample files (profile probe,
# AI proposal samples) and reads source lines. A timeout names the one that ran, not always the path walk.
_SAMPLE = ('sample_timeout', '표본 파일 읽기가 제한 시간 안에 끝나지 않았습니다.',
           '표본 파일 수를 줄이거나, 공유 폴더라면 네트워크 연결을 확인하고 다시 시도하세요.')
TIMEOUTS = {
    # -609: the validate screen picks its sample files itself, so do not ask to reduce them there
    'profile_probe_worker.py': ('sample_timeout', '표본 파일 읽기가 제한 시간 안에 끝나지 않았습니다.',
                                '공유 폴더라면 네트워크 연결을 확인하고 다시 시도하세요.'),
    'proposal_sample_worker.py': _SAMPLE,
    'pm_candidate_worker.py': ('sample_timeout', 'PM 후보를 찾는 로그 파일 읽기가 제한 시간 안에 끝나지 않았습니다.',
                               '공유 폴더라면 네트워크 연결을 확인하고 다시 시도하세요.'),
    'proposal_check_worker.py': ('check_timeout', 'AI 후보 규칙을 표본에 적용해 보는 검사가 제한 시간 안에 끝나지 않았습니다.',
                                 '규칙이 지나치게 복잡할 수 있습니다. 같은 표본으로 다시 생성해 보고, 반복되면 오류 상세를 전달하세요.'),
    'source_worker.py': ('source_timeout', '원문 로그 읽기가 제한 시간 안에 끝나지 않았습니다.',
                         '원본 로그 폴더에 접근할 수 있는지, 공유 폴더라면 네트워크 연결을 확인하고 다시 시도하세요.'),
}
PATH_TIMEOUT = ('path_timeout', '로그 경로 조회가 제한 시간 안에 끝나지 않았습니다.',
                '공유 폴더라면 네트워크 연결을 확인하고 다시 시도하세요. 상위 폴더를 골랐다면 날짜 폴더 하나를 직접 골라 범위를 줄여 보세요.')


# -609: a full runner or a crashed worker is not a log-path problem unless the path walk is what ran.
WORK = {'catalog_worker.py': '로그 경로 조회', 'module_discovery_worker.py': '모듈 찾기',
        'pm_candidate_worker.py': 'PM 후보 찾기', 'profile_probe_worker.py': '표본 파일 읽기',
        'proposal_sample_worker.py': 'AI 표본 읽기', 'proposal_check_worker.py': 'AI 후보 규칙 검사',
        'source_worker.py': '원문 로그 읽기'}
WORKER_FAILED = '반복되면 앱을 다시 실행하세요. 보안 프로그램이 SHERLOG의 Python 실행을 막는지도 확인하세요.'


def work_name(worker: Path) -> str:
    return WORK.get(worker.name, '로그 경로 조회')


def timeout_error(worker: Path) -> ApiError:
    cause, message, action = TIMEOUTS.get(worker.name, PATH_TIMEOUT)
    return ApiError(503, 'QUERY_BUDGET_EXCEEDED', message, details=budget_details(cause), retryable=True, action=action)


def busy_error(worker: Path) -> ApiError:
    return ApiError(503, 'BUSY', f'다른 조회·검사 작업이 진행 중이라 {work_name(worker)}을(를) 시작하지 못했습니다. '
                    '잠시 후 다시 시도하세요.', retryable=True)


def failed_error(worker: Path) -> ApiError:
    return ApiError(503, 'ROOT_UNAVAILABLE', f'{work_name(worker)} 작업이 비정상 종료됐습니다.',
                    retryable=True, action='다시 시도하세요. ' + WORKER_FAILED)


def worker_error(code: str, worker: Path) -> ApiError | None:
    """This runner's error for `code`, in our own words; None for any other code. For callers that must not pass on
    an error object they did not build (the AI provider runs this runner for its rule checks)."""
    return {'BUSY': busy_error, 'QUERY_BUDGET_EXCEEDED': timeout_error, 'ROOT_UNAVAILABLE': failed_error}.get(
        code, lambda _: None)(worker)


class CatalogRunner:
    def __init__(self, *, timeout=5, max_workers=2):
        self.timeout = timeout
        self.max_workers = max_workers
        self.active = 0
        self.children = set()
        self.tasks = set()
        self.closed = False

    async def run(self, payload, *, worker=None, timeout=None):
        if self.closed or self.active >= self.max_workers:
            raise busy_error(worker or WORKER)
        wire = json.dumps(payload, ensure_ascii=True, allow_nan=False).encode('ascii')
        if len(wire) > MAX_BYTES:
            raise ApiError(503, 'QUERY_BUDGET_EXCEEDED', '경로 조회 요청이 너무 큽니다.', details=budget_details('size_limit'),
                           retryable=True, action='선택한 날짜·파일 수를 줄여 다시 시도하세요.')
        self.active += 1
        task = asyncio.current_task()
        self.tasks.add(task)
        process = None
        creation = None
        try:
            creation = asyncio.create_task(asyncio.create_subprocess_exec(
                sys.executable, '-B', '-X', 'utf8', str(worker or WORKER), cwd=(worker or WORKER).parent.parent,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
            ))
            process = await asyncio.shield(creation)
            self.children.add(process)
            try:
                output, _ = await asyncio.wait_for(process.communicate(wire), timeout or self.timeout)
            except TimeoutError:
                debug_log.event('worker_timeout', worker=(worker or WORKER).name, seconds=timeout or self.timeout)
                raise timeout_error(worker or WORKER) from None
            if process.returncode != 0 or len(output) > MAX_BYTES:
                debug_log.event('worker_failed', worker=(worker or WORKER).name, returncode=process.returncode, output_bytes=len(output))
                if (worker or WORKER).name == 'catalog_worker.py':
                    raise ApiError(503, 'ROOT_UNAVAILABLE', '경로 조회를 완료할 수 없습니다.', retryable=True)
                raise failed_error(worker or WORKER)
            return json.loads(output)
        except (OSError, ValueError):
            debug_log.exception('worker_run', worker=(worker or WORKER).name)
            raise ApiError(503, 'ROOT_UNAVAILABLE', f'{work_name(worker or WORKER)} 작업을 실행할 수 없습니다.',
                           retryable=True, action='다시 시도하세요. ' + WORKER_FAILED) from None
        finally:
            if process is None and creation is not None:
                # Cancellation can arrive while the OS is creating the child.
                try:
                    process = await creation
                except OSError:
                    pass
            if process is not None:
                if process.returncode is None:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                # Drain pipes after a cancelled communicate; waiting without
                # draining can deadlock when a child filled the stdout buffer.
                await process.communicate()
                self.children.discard(process)
            self.active -= 1
            self.tasks.discard(task)

    async def close(self):
        self.closed = True
        tasks = tuple(task for task in self.tasks if task is not asyncio.current_task())
        for task in tasks:
            if not task.cancelling():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
