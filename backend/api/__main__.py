"""python -m api: bootstrap JSON from stdin, ready JSON on stdout."""
import asyncio
import json
import logging
import os
from pathlib import Path
import platform
import socket
import sqlite3
import sys
import threading
import time

import uvicorn

# The source-tree worker starts with cwd=backend; its sibling ai package is at
# the repository root. The packaged worker already has app/ai on its isolated
# _pth and does not modify import paths here.
_source_root = Path(__file__).resolve().parents[2]
if (_source_root / 'ai' / 'toby' / '__init__.py').is_file():
    sys.path.append(str(_source_root))

from api.ai_providers import create_providers
from api.app import create_app
from api.config import AiConnection, LocalConfig
from api.job_executor import run_job
from api.process_ownership import own_worker_tree
from parsing import debug_log


class LocalServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started and not self.should_exit:
            print(json.dumps({'type': 'ready', 'port': sockets[0].getsockname()[1]}), flush=True)


def control_frame():
    """Do not hold a blocking CRT stdin read while Windows spawn inherits stdio."""
    descriptor = sys.stdin.fileno()
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        import msvcrt
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.PeekNamedPipe.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                                        ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p)
        kernel.PeekNamedPipe.restype = wintypes.BOOL
        handle = msvcrt.get_osfhandle(descriptor)
        def available():
            count = wintypes.DWORD()
            if not kernel.PeekNamedPipe(handle, None, 0, None, ctypes.byref(count), None):
                if ctypes.get_last_error() in (109, 232):  # Broken/disconnected parent pipe.
                    return -1
                raise OSError('Parent pipe unavailable.')
            return count.value
    else:
        import select
        def available():
            return 1 if select.select([descriptor], [], [], .05)[0] else 0
    result = b''
    while len(result) <= 1024:
        count = available()
        if count < 0:
            return result
        if not count:
            time.sleep(.05)
            continue
        chunk = os.read(descriptor, min(count, 1025 - len(result)))
        if not chunk:
            return result
        result += chunk
        if b'\n' in result:
            return result
    return result


def watch_parent(server, loop):
    """Only the parent's private stdin pipe controls shutdown; never an HTTP route."""
    try:
        frame = control_frame()
        if frame and (len(frame) > 1024 or not frame.endswith(b'\n') or
                      json.loads(frame) != {'type': 'shutdown'}):
            print('SHERLOG control rejected.', file=sys.stderr)
    except (ValueError, OSError):
        print('SHERLOG control rejected.', file=sys.stderr)
    finally:
        try:
            loop.call_soon_threadsafe(setattr, server, 'should_exit', True)
        except RuntimeError:
            pass  # The owned server already finished.


async def serve(config: LocalConfig):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen(128)
        app = create_app(config, job_executor=run_job, **create_providers(config.ai))
        server = LocalServer(uvicorn.Config(app, host='127.0.0.1', port=0,
                                           access_log=False, proxy_headers=False, log_level='warning',
                                           timeout_graceful_shutdown=8))
        threading.Thread(target=watch_parent, args=(server, asyncio.get_running_loop()), daemon=True).start()
        await server.serve(sockets=[listener])


def connection(ai):
    """A bad AI value disables AI only; non-AI analysis must still start (-193)."""
    if ai is None:
        return None
    try:
        return AiConnection(**ai)
    except (ValueError, TypeError):
        debug_log.exception('ai_connection')
        logging.getLogger('sherlog.api').warning('AI connection rejected; AI requests stay unavailable.')
        return None


def main(*, worker_job_name=None):
    # Pipes must use the same UTF-8 encoding on Windows and Linux, including
    # Korean startup diagnostics raised before the HTTP server is ready.
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s %(message)s', stream=sys.stderr)
    debug_log.install()
    debug_log.event('backend_start', python=platform.python_version(), os=platform.platform(), sqlite=sqlite3.sqlite_version,
                    cpus=os.cpu_count(), worker=worker_job_name is not None)
    try:
        # Raw readline avoids prefetching a shutdown command that follows bootstrap.
        bootstrap = sys.stdin.buffer.raw.readline(4097)
        if len(bootstrap) > 4096 or not bootstrap.endswith(b'\n'):
            raise ValueError('Invalid bootstrap frame.')
        data = json.loads(bootstrap)
        if not isinstance(data, dict) or not {'session', 'result_directory'} <= data.keys() or set(data) - {'session', 'result_directory', 'sqlite_synchronous', 'ai'}:
            raise ValueError('Invalid bootstrap fields.')
        if not isinstance(data['result_directory'], str) or not data['result_directory']:
            raise ValueError('Invalid result directory.')
        ai = data.get('ai')
        if ai is not None and (not isinstance(ai, dict) or not {'base_url', 'model'} <= ai.keys() or set(ai) - {'base_url', 'model', 'api_key'}):
            raise ValueError('Invalid AI connection fields.')
        config = LocalConfig(session_token=data['session'], result_directory=data['result_directory'],
                             sqlite_synchronous=data.get('sqlite_synchronous', 'FULL'), ai=connection(ai), default_profile=True)
    except (ValueError, KeyError, TypeError):
        debug_log.exception('backend_bootstrap')
        print('SHERLOG bootstrap rejected.', file=sys.stderr)
        return 2
    try:
        worker_job = own_worker_tree(worker_job_name)
        asyncio.run(serve(config))
    except Exception:
        debug_log.exception('backend_startup')
        print('SHERLOG startup failed.', file=sys.stderr)
        return 1
    debug_log.event('backend_stop')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
