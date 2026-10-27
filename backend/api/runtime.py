"""A lifespan-owned injection seam for the later Repository/worker runtime."""
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import AsyncContextManager, Callable, Protocol

from fastapi import Request

from api.errors import ApiError


class Runtime(Protocol):
    def is_ready(self) -> bool: ...


@dataclass
class PlatformRuntime:
    ready: bool = False

    def is_ready(self) -> bool:
        return self.ready


@asynccontextmanager
async def open_runtime():
    # No DB, parser or worker is opened by the HTTP foundation itself.
    runtime = PlatformRuntime(ready=True)
    try:
        yield runtime
    finally:
        runtime.ready = False


RuntimeFactory = Callable[[], AsyncContextManager[Runtime]]


def get_runtime(request: Request) -> Runtime:
    runtime = request.app.state.runtime
    if runtime is None:
        raise ApiError(503, 'NOT_READY', '백엔드가 준비되지 않았습니다.', retryable=True)
    return runtime
