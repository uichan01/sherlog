"""여러 파일을 작업자 프로세스로 나눠 파싱한다(docs/architecture/DATA_ARCHITECTURE.md 9장).

결과는 파일이 끝나는 순서대로 하나씩 내보낸다. 하루치(약 200만~250만 줄, 추정)가 메모리에 쌓이지 않도록
작업자에게는 작업자 수의 두 배까지만 미리 맡기고, 호출하는 쪽이 결과를 받아 가야 다음 파일을 맡긴다.
호출하는 쪽은 받은 결과를 바로 저장하고 버린다.

파이썬 re는 실행 중에 멈출 수 없다. 그래서 정규식이 폭주하면 작업자 프로세스를 끝내는 수밖에 없다.
- 시간 제한 동안 어떤 파일도 끝나지 않으면 그때 돌던 파일을 의심으로 보고 작업자를 모두 끝낸다.
  나머지 파일은 새 작업자로 이어서 처리한다.
- 의심 파일은 하나씩 따로 다시 돌려, 거기서도 시간을 넘기면 그 파일만 timeout으로 실패 처리한다.
  대기열에 있다가 함께 끝내진 파일이 억울하게 실패하지 않게 하기 위해서다.

Windows에서는 작업자가 진입점 모듈을 다시 불러오므로 진입점은 if __name__ == "__main__": 아래에서 실행한다.
PyInstaller로 묶으면 그 첫 줄에서 multiprocessing.freeze_support()를 불러야 한다.
"""

import os
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path
from typing import Dict, Generator, Iterable, List, NamedTuple, Optional, Tuple

from parsing.engine import IncrementalRead, read_incremental
from parsing.models import FileState, LogFile
from parsing.profile import ParsingProfile


class FileJob(NamedTuple):
    path: Path
    log_file: LogFile
    state: Optional[FileState] = None  # 지난번 상태. 없으면 처음부터 읽는다


class FileResult(NamedTuple):
    job: FileJob
    read: Optional[IncrementalRead]  # 실패하면 None
    error: Optional[str] = None  # "timeout" 또는 예외 내용


Item = Tuple[FileJob, dict]  # job과 read_incremental에 넘길 인자


def parse_files(
    jobs: Iterable[FileJob],
    profile: ParsingProfile,
    *,
    pm: Optional[str] = None,
    pm_aliases: Optional[Dict[str, str]] = None,
    workers: Optional[int] = None,
    timeout_s: float = 30.0,
) -> Generator[FileResult, None, None]:
    """파일이 끝나는 순서대로 FileResult를 하나씩 내보낸다. 모든 job에 대해 정확히 하나씩 나온다.

    다 받기 전에 그만두려면 close()를 부른다. 돌던 작업자도 함께 끝난다.
    """
    by_type = {t.log_type: t for t in profile.log_types}
    # 프로파일에 없는 log_type이 있으면 작업자를 띄우기 전에 KeyError로 멈춘다
    items = [
        (job, dict(path=job.path, log_file=job.log_file, log_profile=by_type[job.log_file.log_type],
                   profile_version=profile.version_id, state=job.state, pm=pm, pm_aliases=pm_aliases))
        for job in jobs
    ]
    suspects = yield from _run_pool(items, workers, timeout_s)
    for item in suspects:
        for job, _ in (yield from _run_pool([item], 1, timeout_s)):
            yield FileResult(job, None, "timeout")


def _run_pool(items: List[Item], workers: Optional[int], timeout_s: float) -> Generator[FileResult, None, List[Item]]:
    """items를 돌려 끝나는 대로 내보내고, 시간 안에 끝나지 않아 폭주가 의심되는 item을 돌려준다."""
    suspects: List[Item] = []
    queue = deque(items)
    ahead = 2 * (workers or os.cpu_count() or 1)
    while queue:
        pool = ProcessPoolExecutor(max_workers=workers)
        try:
            futures = {}
            while queue or futures:
                while queue and len(futures) < ahead:
                    item = queue.popleft()
                    # shortcut: 작업자 프로세스가 죽으면(BrokenProcessPool) 남은 파일은 결과 없이 예외로 끝난다. 실제로 겪으면 새 작업자로 이어 돌린다.
                    futures[pool.submit(read_incremental, **item[1])] = item
                finished, _ = wait(futures, timeout=timeout_s, return_when=FIRST_COMPLETED)
                if not finished:
                    break
                for future in finished:
                    job = futures.pop(future)[0]  # 내보낸 결과를 여기서 붙잡고 있지 않는다
                    error = future.exception()
                    yield FileResult(job, None, f"{type(error).__name__}: {error}") if error else FileResult(job, future.result())
            if not futures:
                pool.shutdown()
                return suspects
            # 작업자에게 넘어간 것만 의심한다. 그런 것이 안 보이면 남은 것을 모두 의심한다(무한 반복 방지)
            stuck = [f for f in futures if f.running()] or list(futures)
            suspects += [futures[f] for f in stuck]
            queue.extend(futures[f] for f in futures if f not in stuck)
        finally:
            _kill(pool)  # 정상 종료 뒤에는 아무 일도 하지 않는다. 중간에 멈추거나 그만두면 작업자를 끝낸다
    return suspects


def _kill(pool: ProcessPoolExecutor) -> None:
    # shortcut: 3.12에는 작업자를 끝내는 공개 API가 없어 내부 _processes를 쓴다. 3.14의 terminate_workers()로 바꾼다.
    for process in list((getattr(pool, "_processes", None) or {}).values()):
        process.terminate()
    pool.shutdown(wait=False, cancel_futures=True)
