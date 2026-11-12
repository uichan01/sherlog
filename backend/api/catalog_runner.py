"""Bounded child processes make blocked share/regex work cancellable."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys

from api.errors import ApiError
from parsing import debug_log

WORKER = Path(__file__).with_name('catalog_worker.py')
MAX_BYTES = 8 * 1024 * 1024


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
            raise ApiError(503, 'BUSY', '경로 조회가 혼잡합니다. 잠시 후 다시 시도하세요.', retryable=True)
        wire = json.dumps(payload, ensure_ascii=True, allow_nan=False).encode('ascii')
        if len(wire) > MAX_BYTES:
            raise ApiError(503, 'QUERY_BUDGET_EXCEEDED', '조회 크기 한도를 초과했습니다.', retryable=True)
        self.active += 1
        task = asyncio.current_task()
        self.tasks.add(task)
        process = None
        creation = None
        try:
            creation = asyncio.create_task(asyncio.create_subprocess_exec(
                sys.executable, *(['-s'] if sys.flags.no_user_site else []),
                '-B', '-X', 'utf8', str(worker or WORKER), cwd=(worker or WORKER).parent.parent,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
            ))
            process = await asyncio.shield(creation)
            self.children.add(process)
            try:
                output, _ = await asyncio.wait_for(process.communicate(wire), timeout or self.timeout)
            except TimeoutError:
                debug_log.event('worker_timeout', worker=(worker or WORKER).name, seconds=timeout or self.timeout)
                raise ApiError(503, 'QUERY_BUDGET_EXCEEDED', '경로 조회 시간이 초과되었습니다. 연결 상태를 확인하세요.', retryable=True) from None
            if process.returncode != 0 or len(output) > MAX_BYTES:
                debug_log.event('worker_failed', worker=(worker or WORKER).name, returncode=process.returncode, output_bytes=len(output))
                raise ApiError(503, 'ROOT_UNAVAILABLE', '경로 조회를 완료할 수 없습니다.', retryable=True)
            return json.loads(output)
        except (OSError, ValueError):
            debug_log.exception('worker_run', worker=(worker or WORKER).name)
            raise ApiError(503, 'ROOT_UNAVAILABLE', '경로 조회를 실행할 수 없습니다.', retryable=True) from None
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
