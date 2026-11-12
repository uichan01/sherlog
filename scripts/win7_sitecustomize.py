"""CPython 3.8 runtime compatibility, loaded by the Win7 bundle only."""
import asyncio
from contextlib import asynccontextmanager
import contextvars
from functools import partial
from pathlib import PurePath
import sqlite3


class Win7Task(asyncio.Task):
    """Keep cancellation requests visible while a task drains its cleanup."""

    def __init__(self, coroutine, *, loop):
        super().__init__(coroutine, loop=loop)
        self._cancel_requests = 0

    def cancel(self, msg=None):
        # Uvicorn can pass a message when its graceful-shutdown budget runs out.
        # CPython 3.8 delivers cancellation without a message.
        accepted = super().cancel()
        if accepted:
            self._cancel_requests += 1
        return accepted

    def cancelling(self):
        return self._cancel_requests

    def uncancel(self):
        self._cancel_requests = max(0, self._cancel_requests - 1)
        return self._cancel_requests


class Win7EventLoopPolicy(asyncio.DefaultEventLoopPolicy):
    def new_event_loop(self):
        loop = super().new_event_loop()
        loop.set_task_factory(self._task_factory)
        return loop

    @staticmethod
    def _task_factory(loop, coroutine):
        return Win7Task(coroutine, loop=loop)


@asynccontextmanager
async def timeout(delay):
    """Apply the app's timeout without swallowing an independent cancellation."""
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    initial_cancels = task.cancelling()
    expired = False

    def expire():
        nonlocal expired
        expired = task.cancel()

    handle = None if delay is None else loop.call_later(delay, expire)
    try:
        yield
    except asyncio.CancelledError as error:
        if expired and task.cancelling() <= initial_cancels + 1:
            raise TimeoutError from error
        raise
    finally:
        if handle is not None:
            handle.cancel()
        if expired:
            task.uncancel()


async def to_thread(function, /, *args, **kwargs):
    context = contextvars.copy_context()
    call = partial(context.run, function, *args, **kwargs)
    return await asyncio.get_running_loop().run_in_executor(None, call)


def is_relative_to(path, *other):
    try:
        path.relative_to(*other)
    except ValueError:
        return False
    return True


asyncio.to_thread = to_thread
asyncio.TimeoutError = asyncio.exceptions.TimeoutError = TimeoutError
PurePath.is_relative_to = is_relative_to
if not hasattr(asyncio.Task, 'cancelling'):
    asyncio.set_event_loop_policy(Win7EventLoopPolicy())
    asyncio.timeout = timeout

# Python 3.8 exposes authorizer codes but omits SQLite's result-code names.
for name, value in {
    'PERM': 3, 'BUSY': 5, 'LOCKED': 6, 'READONLY': 8, 'INTERRUPT': 9, 'IOERR': 10, 'CORRUPT': 11,
    'FULL': 13, 'CANTOPEN': 14, 'CONSTRAINT': 19, 'AUTH': 23, 'NOTADB': 26,
}.items():
    setattr(sqlite3, 'SQLITE_' + name, value)
