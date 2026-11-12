"""여러 파일을 작업자 프로세스로 나눠 파싱한다(docs/architecture/DATA_ARCHITECTURE.md 9장).

결과는 파일이 끝나는 순서대로 하나씩 내보낸다. 하루치(약 200만~250만 줄, 추정)가 메모리에 쌓이지 않도록
작업자마다 한 파일씩만 맡기고, 결과도 한 번에 하나만 받는다. 받지 않은 결과는 작업자 쪽 파이프에 남아 있다.
호출하는 쪽은 받은 결과를 바로 저장하고 버린다.

파이썬 re는 실행 중에 멈출 수 없다. 그래서 파일 하나가 시간 제한을 넘기면 그 작업자를 끝내고
그 파일만 timeout으로 실패 처리한 뒤 새 작업자로 이어서 처리한다.
작업자마다 파이프를 따로 둔다. concurrent.futures처럼 공유 큐를 읽는 배경 스레드가 없어서,
작업자를 중간에 끝내도 프로그램 종료가 멈추지 않는다.

일시 오류(파일 잠김 같은 OS 오류, 작업자 비정상 종료)는 그 파일만 잠깐 뒤 한 번 더 해 본다(-256). 시간 초과·없는 파일·
그 밖의 예외는 다시 해도 같으므로 바로 실패로 낸다. 어느 쪽이든 job마다 결과는 하나다.

Windows에서는 작업자가 진입점 모듈을 다시 불러오므로 진입점은 if __name__ == "__main__": 아래에서 실행한다.
설치본은 동봉한 embeddable Python(sys.executable)으로 작업자를 띄우므로 freeze_support()는 필요 없다(-88).
"""

import multiprocessing
import os
import time
from collections import deque
from functools import partial
from multiprocessing.connection import wait
from pathlib import Path
from typing import Any, Callable, Dict, Generator, Iterable, List, NamedTuple, Optional, Tuple

from parsing.engine import FileTooLarge, IncrementalRead, read_incremental
from parsing.models import FileState, LogFile
from parsing.profile import ParsingProfile
from parsing import debug_log

MAX_WORKERS = 61  # Windows에서 한 번에 기다릴 수 있는 핸들 수(64)보다 작게
# 하루 규모 측정(9장)에서 작업자 8개를 넘으면 부모가 결과를 받는 속도에 막혀 빨라지지 않고 메모리만 늘었다
DEFAULT_WORKERS = min(os.cpu_count() or 1, 4)
RETRY_DELAY_S = 2.0  # 일시 오류로 다시 해 볼 때 기다리는 시간. 설비가 쓰는 중인 파일의 잠금이 풀릴 틈


class FileJob(NamedTuple):
    path: Path
    log_file: LogFile
    state: Optional[FileState] = None  # 지난번 상태. 없으면 처음부터 읽는다
    pm: Optional[str] = None  # 경로로 정한 PM. 알람처럼 줄마다 PM이 적힌 파일은 None


class FileResult(NamedTuple):
    job: FileJob
    read: Optional[IncrementalRead]  # 실패하면 None. parse_files(reader=...)면 그 함수의 결과(-560: api.event_rows.RowRead)
    error: Optional[str] = None  # "timeout"·"too_large"(크기 상한 초과, -513)·"unknown_log_type" 또는 예외 내용


Item = Tuple[FileJob, dict]  # job과 작업 함수에 넘길 인자


def parse_files(
    jobs: Iterable[FileJob],
    profile: ParsingProfile,
    *,
    pm_aliases: Optional[Dict[str, str]] = None,
    workers: Optional[int] = None,
    timeout_s: float = 30.0,
    cancel_event=None,
    reader: Callable[..., Any] = read_incremental,
) -> Generator[FileResult, None, None]:
    """파일이 끝나는 순서대로 FileResult를 하나씩 내보낸다. 모든 job에 대해 정확히 하나씩 나온다.

    다 받기 전에 그만두려면 close()를 부른다. 돌던 작업자도 함께 끝난다.
    reader는 작업자에서 read_incremental 대신 돌릴 함수다. 같은 인자를 받고 결과를 작업자 쪽에서 가공해
    보낼 때 쓴다(-560: 분석 저장은 DB 행 모양으로 받는다, api.event_rows.read_rows). 모듈 수준 함수여야 한다.
    """
    by_type = {t.log_type: t for t in profile.log_types}
    jobs = list(jobs)
    # 프로파일에 없는 log_type이 있으면 작업자를 띄우기 전에 KeyError로 멈춘다
    items = [
        (job, dict(path=job.path, log_file=job.log_file, log_profile=by_type[job.log_file.log_type],
                   profile_version=profile.version_id, state=job.state, pm=job.pm, pm_aliases=pm_aliases))
        for job in jobs
        if job.log_file.log_type is not None
    ]
    for job in jobs:
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError('File work cancelled.')
        if job.log_file.log_type is None:  # 이름 규칙에 안 맞는 파일은 읽을 규칙이 없다. 읽지 않고 실패로 알린다
            yield FileResult(job, None, "unknown_log_type")
    for result in run_jobs(items, reader, workers=workers, timeout_s=timeout_s, cancel_event=cancel_event):
        yield FileResult(*result)
        del result  # release the prior payload before requesting/unpickling another file


def run_jobs(
    items: List[Item], fn: Callable[..., Any], *, workers: Optional[int] = None, timeout_s: float = 30.0,
    cancel_event=None, mp_context=None,
) -> Generator[Tuple[FileJob, Any, Optional[str]], None, None]:
    """item마다 fn(**인자)를 작업자에서 돌려 (job, 결과, 실패 사유)를 끝나는 순서대로 내보낸다. 검증기도 쓴다."""
    queue = deque((job, kwargs, 0) for job, kwargs in items)  # 세 번째 값은 지금까지 다시 해 본 횟수
    pool = [_Worker(mp_context) for _ in range(min(workers or DEFAULT_WORKERS, MAX_WORKERS, len(queue)))]
    try:
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise InterruptedError('File work cancelled.')
            for worker in pool:
                if worker.job is None and queue:
                    job, kwargs, retries = queue.popleft()
                    worker.start(partial(_after, RETRY_DELAY_S, fn) if retries else fn, job, kwargs,
                                 timeout_s + (RETRY_DELAY_S if retries else 0))
                    worker.retries = retries
            busy = [w for w in pool if w.job is not None]
            if not busy:
                return
            delay = max(0.0, min(w.deadline for w in busy) - time.monotonic())
            ready = wait([w.conn for w in busy], timeout=min(delay, .05) if cancel_event is not None else delay)
            if cancel_event is not None and cancel_event.is_set():
                raise InterruptedError('File work cancelled.')
            now, timed_out = time.monotonic(), []
            for i, worker in enumerate(pool):  # 판정을 먼저 다 하고 내보낸다. 호출하는 쪽이 오래 붙잡아도 판정이 낡지 않는다
                if worker.job is not None and worker.conn not in ready and now >= worker.deadline:
                    timed_out.append(worker.job)
                    worker.stop()  # 폭주한 정규식은 멈출 수 없어 작업자를 끝낸다
                    pool[i] = _Worker(mp_context)
            for job in timed_out:
                yield job, None, "timeout"
            for i, worker in enumerate(pool):
                if worker.job is not None and worker.conn in ready:
                    try:
                        value, error, transient = worker.conn.recv()
                    except (EOFError, OSError):
                        value, error, transient = None, "작업자가 비정상 종료했다", True
                        worker.stop()
                        pool[i] = _Worker(mp_context)
                    job, worker.job = worker.job, None
                    if transient and not worker.retries:  # 일시 오류는 그 파일만 뒤로 돌려 한 번 더 해 본다
                        queue.append((job, worker.kwargs, 1))
                    else:
                        yield job, value, error
                    del job, value, error
                    break  # 한 번에 하나만 받는다. 나머지는 작업자 쪽 파이프에 둔 채 다음 차례에 받는다
    finally:
        for worker in pool:
            worker.stop()


class _Worker:
    """작업자 프로세스 하나와 그 파이프. 한 번에 한 job만 맡는다."""

    def __init__(self, context=None) -> None:
        context = context or multiprocessing
        self.conn, child = context.Pipe()
        self.process = context.Process(target=_serve, args=(child,), daemon=True)
        self.process.start()
        child.close()  # 작업자가 죽으면 부모 쪽 recv가 막히지 않고 EOFError가 나도록 부모의 사본을 닫는다
        self.job: Optional[FileJob] = None
        self.kwargs: dict = {}
        self.retries = 0
        self.deadline = 0.0

    def start(self, fn, job: FileJob, kwargs: dict, timeout_s: float) -> None:
        self.conn.send((fn, kwargs))
        self.job, self.kwargs, self.deadline = job, kwargs, time.monotonic() + timeout_s

    def stop(self) -> None:
        self.process.terminate()
        self.process.join(timeout=5)
        self.conn.close()


def _after(delay_s: float, fn: Callable[..., Any], /, **kwargs) -> Any:
    """다시 해 볼 때 작업자 쪽에서 잠깐 기다렸다가 돌린다."""
    time.sleep(delay_s)
    return fn(**kwargs)


def _serve(conn) -> None:
    """작업자 프로세스의 본체. 받은 작업을 하나씩 돌려 (결과, 실패 사유, 일시 오류인지)를 돌려보낸다."""
    while True:
        try:
            fn, kwargs = conn.recv()
        except EOFError:  # 부모가 끝났다
            return
        try:
            conn.send((fn(**kwargs), None, False))
        except FileTooLarge:  # 다시 읽어도 같다. 다른 실패와 구분해 그 파일만 빼게 한다(-513)
            conn.send((None, "too_large", False))
        except Exception as e:  # 잠긴 파일 같은 OS 오류는 다시 해 볼 만하다. 없는 파일은 다시 해도 없다
            debug_log.exception('parse_file')
            conn.send((None, f"{type(e).__name__}: {e}", isinstance(e, OSError) and not isinstance(e, FileNotFoundError)))
